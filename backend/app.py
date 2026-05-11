"""FastAPI application — FX trade query service."""

import logging
import traceback
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")

from dotenv import load_dotenv
_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_ENV_FILE, override=True)

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .llm_parser.parser import rule_based_parse, compute_comparison_dates
from .llm_parser.llm_client import llm_parse
from .llm_parser.rules_engine import gatekeep, reload_rules
from .llm_parser.prompt_builder import build_system_prompt, invalidate_cache
from .db.query_builder import TradeQueryBuilder
from .db.connection import get_db

logger = logging.getLogger(__name__)

app = FastAPI(title="Smart BI", version="1.0.0")

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


def _build_comparison_sql(parsed, sql, date_start, date_end):
    """Rebuild the SQL with comparison date range, matching the same query type."""
    buy_sell = parsed.get("buy_sell") or None
    cust_name = parsed.get("cust_name") or None
    special_states = parsed.get("special_states")
    if isinstance(special_states, str) and special_states:
        special_states = [s.strip() for s in special_states.split(",")]
    else:
        special_states = None

    amount_filter = parsed.get("amount_filter")
    top_n = parsed.get("top_n")
    comparison = parsed.get("comparison")  # yoy or mom

    if amount_filter:
        return TradeQueryBuilder.build_filtered_query(
            product_type=parsed["product_type"],
            date_start=date_start, date_end=date_end,
            special_states=special_states, buy_sell=buy_sell,
            bank_name=parsed["bank_name"] or None,
            amount_op=amount_filter["amount_op"],
            amount_value=amount_filter["amount_value"],
            hedge_ratio=parsed.get("hedge_ratio", False),
            dimension=parsed.get("dimension", "bank"),
            cust_name=cust_name, appid=parsed.get("appid"),
        )
    elif top_n and top_n > 0:
        return TradeQueryBuilder.build_ranking_query(
            product_type=parsed["product_type"],
            date_start=date_start, date_end=date_end,
            special_states=special_states, buy_sell=buy_sell,
            bank_name=parsed["bank_name"] or None, top_n=top_n,
            dimension=parsed.get("dimension", "bank"),
            hedge_ratio=parsed.get("hedge_ratio", False),
            cust_name=cust_name, appid=parsed.get("appid"),
        )
    elif parsed.get("hedge_ratio"):
        return TradeQueryBuilder.build_hedge_ratio_query(
            product_type=parsed["product_type"],
            date_start=date_start, date_end=date_end,
            special_states=special_states, buy_sell=buy_sell,
            bank_name=parsed["bank_name"] or None,
            dimension=parsed.get("dimension", "bank"),
            cust_name=cust_name, appid=parsed.get("appid"),
        )
    elif parsed.get("aggregate"):
        return TradeQueryBuilder.build_aggregate_query(
            product_type=parsed["product_type"],
            date_start=date_start, date_end=date_end,
            special_states=special_states, buy_sell=buy_sell,
            bank_name=parsed["bank_name"] or None,
            cust_name=cust_name, appid=parsed.get("appid"),
            dimension=parsed.get("dimension"),
        )
    else:
        return TradeQueryBuilder.build_query(
            product_type=parsed["product_type"],
            date_start=date_start, date_end=date_end,
            special_states=special_states, buy_sell=buy_sell,
            bank_name=parsed["bank_name"] or None,
            cust_name=cust_name, appid=parsed.get("appid"),
        )


def _compute_comparison(current_rows, compare_rows, comparison, date_start, date_end, cmp_start, cmp_end):
    """Compute change_amount and change_rate from current and comparison rows.

    For aggregate queries: compares TOTAL_AMOUNT (column index 1) and TRADE_COUNT (column index 2).
    For ranking/detail queries: sums TOTAL_AMOUNT across all rows.
    """
    if not current_rows or not compare_rows:
        return None

    # Detect if this is a ranking/detail query (multiple rows) or aggregate (single row)
    current_row = current_rows[0]
    compare_row = compare_rows[0]

    # TOTAL_AMOUNT is typically the second column (index 1), first is the dimension label
    try:
        if len(current_row) >= 2:
            amt_idx = 1  # TOTAL_AMOUNT
            current_amt = float(current_row[amt_idx]) if current_row[amt_idx] is not None else 0
            compare_amt = float(compare_row[amt_idx]) if compare_row[amt_idx] is not None else 0
        else:
            current_amt = float(current_row[0]) if current_row[0] is not None else 0
            compare_amt = float(compare_row[0]) if compare_row[0] is not None else 0
    except (ValueError, IndexError, TypeError):
        return None

    change_amount = current_amt - compare_amt
    if compare_amt != 0:
        change_rate = round(abs(change_amount / compare_amt) * 100, 2)
    else:
        change_rate = None

    label_map = {"yoy": "同比", "mom": "环比"}
    return {
        "type": comparison,
        "label": label_map.get(comparison, comparison),
        "current_period": f"{date_start} ~ {date_end}",
        "compare_period": f"{cmp_start} ~ {cmp_end}",
        "current_amount": round(current_amt, 2),
        "compare_amount": round(compare_amt, 2),
        "change_amount": round(change_amount, 2),
        "change_rate": change_rate,
    }


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/reload-rules")
def api_reload_rules():
    reload_rules()
    invalidate_cache()
    return {"status": "ok", "message": "Rules and prompt cache refreshed"}


@app.post("/api/parse")
async def api_parse(request: Request):
    """解析自然语言为结构化参数（不执行 SQL）。"""
    body = await request.json()
    text = body.get("text", "")

    try:
        system_prompt = build_system_prompt()
        llm_result = llm_parse(text, system_prompt)
        if llm_result is not None:
            parsed = gatekeep(llm_result, text)
            pipeline = "llm+gatekeep"
        else:
            parsed = rule_based_parse(text)
            pipeline = "fallback"

        return {
            "params": parsed,
            "pipeline": pipeline,
        }
    except Exception as exc:
        logger.exception("Parse failed: %s", text)
        return JSONResponse(status_code=500, content={
            "error": f"{type(exc).__name__}: {exc}",
        })


@app.post("/api/query")
async def query(request: Request):
    body = await request.json()
    text = body.get("text", "")
    pre_parsed = body.get("params")  # 前端确认卡传来的结构化参数

    sql = None
    parsed = {}

    try:
        if pre_parsed:
            # 新方式：前端已确认参数，跳过解析直接使用
            parsed = pre_parsed
            logger.info("Using pre-parsed params from frontend")
        else:
            # 旧方式：从自然语言文本解析
            system_prompt = build_system_prompt()
            llm_result = llm_parse(text, system_prompt)
            if llm_result is not None:
                parsed = gatekeep(llm_result, text)
                logger.info("LLM+Gatekeep pipeline used")
            else:
                logger.info("LLM parse returned None, falling back to rule_based_parse")
                parsed = rule_based_parse(text)

        # Normalize empty values before passing to builder
        buy_sell = parsed["buy_sell"] or None
        cust_name = parsed.get("cust_name") or None
        special_states = parsed["special_states"]
        if isinstance(special_states, str) and special_states:
            special_states = [s.strip() for s in special_states.split(",")]
        else:
            special_states = None

        # Step b: build SQL (amount_filter, ranking, aggregate, or detail)
        amount_filter = parsed.get("amount_filter")
        top_n = parsed.get("top_n")
        if amount_filter:
            sql = TradeQueryBuilder.build_filtered_query(
                product_type=parsed["product_type"],
                date_start=parsed["date_start"] or None,
                date_end=parsed["date_end"] or None,
                special_states=special_states,
                buy_sell=buy_sell,
                bank_name=parsed["bank_name"] or None,
                amount_op=amount_filter["amount_op"],
                amount_value=amount_filter["amount_value"],
                hedge_ratio=parsed.get("hedge_ratio", False),
                dimension=parsed.get("dimension", "bank"),
                cust_name=cust_name,
                appid=parsed.get("appid"),
            )
        elif top_n and top_n > 0:
            sql = TradeQueryBuilder.build_ranking_query(
                product_type=parsed["product_type"],
                date_start=parsed["date_start"] or None,
                date_end=parsed["date_end"] or None,
                special_states=special_states,
                buy_sell=buy_sell,
                bank_name=parsed["bank_name"] or None,
                top_n=top_n,
                dimension=parsed.get("dimension", "bank"),
                hedge_ratio=parsed.get("hedge_ratio", False),
                cust_name=cust_name,
                appid=parsed.get("appid"),
            )
        elif parsed.get("hedge_ratio"):
            sql = TradeQueryBuilder.build_hedge_ratio_query(
                product_type=parsed["product_type"],
                date_start=parsed["date_start"] or None,
                date_end=parsed["date_end"] or None,
                special_states=special_states,
                buy_sell=buy_sell,
                bank_name=parsed["bank_name"] or None,
                dimension=parsed.get("dimension", "bank"),
                cust_name=cust_name,
                appid=parsed.get("appid"),
            )
        elif parsed.get("aggregate"):
            sql = TradeQueryBuilder.build_aggregate_query(
                product_type=parsed["product_type"],
                date_start=parsed["date_start"] or None,
                date_end=parsed["date_end"] or None,
                special_states=special_states,
                buy_sell=buy_sell,
                bank_name=parsed["bank_name"] or None,
                cust_name=cust_name,
                appid=parsed.get("appid"),
                dimension=parsed.get("dimension"),
            )
        else:
            sql = TradeQueryBuilder.build_query(
                product_type=parsed["product_type"],
                date_start=parsed["date_start"] or None,
                date_end=parsed["date_end"] or None,
                special_states=special_states,
                buy_sell=buy_sell,
                bank_name=parsed["bank_name"] or None,
                cust_name=cust_name,
                appid=parsed.get("appid"),
            )

        # Step c: execute
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
                cols = [desc[0] for desc in cur.description] if cur.description else []
                rows = [list(row) for row in cur.fetchall()]

        # Step d: comparison (同比/环比)
        comparison = parsed.get("comparison")
        comparison_data = None
        if comparison and sql and rows:
            cmp_start, cmp_end = compute_comparison_dates(
                parsed["date_start"] or "", parsed["date_end"] or "", comparison
            )
            if cmp_start and cmp_end:
                # Build comparison SQL with shifted dates
                cmp_sql = _build_comparison_sql(
                    parsed=parsed, sql=sql,
                    date_start=cmp_start, date_end=cmp_end,
                )
                try:
                    with get_db() as conn:
                        with conn.cursor() as cur:
                            cur.execute(cmp_sql)
                            cmp_rows = [list(row) for row in cur.fetchall()]
                    if cmp_rows:
                        comparison_data = _compute_comparison(
                            current_rows=rows, compare_rows=cmp_rows,
                            comparison=comparison,
                            date_start=parsed["date_start"] or "",
                            date_end=parsed["date_end"] or "",
                            cmp_start=cmp_start, cmp_end=cmp_end,
                        )
                except Exception as exc:
                    logger.warning("Comparison query failed: %s", exc)

    except Exception as exc:
        logger.exception("查询执行失败: %s", text)
        return JSONResponse(status_code=500, content={
            "sql": sql,
            "params": parsed,
            "columns": [],
            "rows": [],
            "row_count": 0,
            "error": f"{type(exc).__name__}: {exc}",
        })

    return {
        "sql": sql,
        "params": parsed,
        "columns": cols,
        "rows": rows,
        "row_count": len(rows),
        "comparison": comparison_data,
        "error": "",
    }


@app.get("/")
def index():
    dist_index = FRONTEND_DIR / "dist" / "index.html"
    if dist_index.exists():
        return FileResponse(dist_index)
    return FileResponse(FRONTEND_DIR / "index.html")


# Serve static assets from Vite build output (production mode)
_dist_assets = FRONTEND_DIR / "dist" / "assets"
if _dist_assets.exists():
    app.mount("/assets", StaticFiles(directory=str(_dist_assets)), name="assets")
