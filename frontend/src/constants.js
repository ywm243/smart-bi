export const COLUMN_LABELS = {
  USDAMOUNT: '折美元金额（万美元）',
  TRADEDATE: '交易日期',
  TRADESTATUS: '状态',
  SPECIALSTATE: '特殊状态',
  APPID: '产品类型',
  BUYORSELL: '买卖方向',
  BANKID: '机构ID',
  DIPNAME: '机构名称',
  CUSTNAME: '客户名称',
  TOTAL_AMOUNT: '总交易量（万美元）',
  TRADE_COUNT: '总笔数',
  HEDGE_RATIO: '套保率',
  DERIVATIVE_AMOUNT: '衍生品交易量（万美元）',
  DERIVATIVE_COUNT: '衍生品笔数',
}

export const AMOUNT_COLS = new Set(['USDAMOUNT', 'TOTAL_AMOUNT', 'DERIVATIVE_AMOUNT'])

export function formatCellValue(colName, rawValue) {
  if (rawValue == null || rawValue === '') {
    if (colName === 'DIPNAME') return '(未识别)'
    if (AMOUNT_COLS.has(colName)) return '0.00'
    if (colName === 'TRADE_COUNT') return '0'
    return ''
  }
  let display = String(rawValue)
  if (AMOUNT_COLS.has(colName)) {
    const num = Number(rawValue)
    if (!isNaN(num)) {
      display = (num / 10000).toLocaleString('en-US', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      })
    }
  } else if (colName === 'HEDGE_RATIO') {
    const num = Number(rawValue)
    if (!isNaN(num)) {
      display = num.toFixed(2) + '%'
    }
  }
  return display
}

export const PRODUCT_TYPE_OPTIONS = [
  { value: 'all', label: '全部' },
  { value: 'spot', label: '即期' },
  { value: 'fwd', label: '远期' },
  { value: 'swap', label: '掉期' },
]

export const BUY_SELL_OPTIONS = [
  { value: '', label: '不限' },
  { value: 'B', label: '买入(B)' },
  { value: 'S', label: '卖出(S)' },
]

export const APP_ID_OPTIONS = [
  { value: null, label: '不限' },
  { value: 1, label: '外汇(1)' },
  { value: 2, label: '结售汇(2)' },
]

export const SPECIAL_STATES = [
  { value: '0', label: '在途' },
  { value: '1', label: '逾期' },
  { value: '2', label: '挂账' },
  { value: '3', label: '展期' },
  { value: '4', label: '提前交割' },
  { value: '5', label: '平仓' },
]

export const DIMENSION_OPTIONS = [
  { value: 'bank', label: '机构名称' },
  { value: 'customer', label: '客户名称' },
  { value: 'customer_id', label: '客户号' },
  { value: 'manager', label: '客户经理ID' },
  { value: 'manager_name', label: '客户经理名称' },
]
