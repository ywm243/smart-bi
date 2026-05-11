<script setup>
import { reactive, ref, onMounted } from 'vue'
import { NConfigProvider, NLayout, zhCN, dateZhCN, NMessageProvider } from 'naive-ui'
import StatusHeader from './components/StatusHeader.vue'
import MessageArea from './components/MessageArea.vue'
import InputArea from './components/InputArea.vue'
import { checkHealth, parseQuery, executeQuery } from './api.js'

const connectionStatus = ref('checking')
const messages = reactive([])
const inputAreaRef = ref(null)

onMounted(async () => {
  try {
    await checkHealth()
    connectionStatus.value = 'connected'
  } catch {
    connectionStatus.value = 'disconnected'
  }
})

async function handleSend(text) {
  messages.push({ type: 'user', text })
  const botIdx = messages.length
  messages.push({ type: 'bot', mode: 'loading' })
  inputAreaRef.value?.focus()

  try {
    const parseResult = await parseQuery(text)
    if (parseResult.error) {
      messages[botIdx] = { type: 'bot', mode: 'error', error: parseResult.error }
      return
    }
    messages[botIdx] = {
      type: 'bot',
      mode: 'confirm',
      params: parseResult.params,
      pipeline: parseResult.pipeline,
      originalText: text,
      querying: false,
      resetting: false,
    }
  } catch (err) {
    messages[botIdx] = { type: 'bot', mode: 'error', error: err.message || String(err) }
  }
}

async function handleConfirm(params, msgIdx) {
  const msg = messages[msgIdx]
  if (!msg || msg.mode !== 'confirm') return

  messages[msgIdx] = { ...msg, querying: true }

  try {
    const result = await executeQuery(params)
    if (result.error) {
      messages[msgIdx] = { type: 'bot', mode: 'error', error: result.error }
      return
    }
    messages[msgIdx] = {
      type: 'bot',
      mode: 'result',
      data: {
        columns: result.columns,
        rows: result.rows,
        row_count: result.row_count,
        sql: result.sql,
        params: result.params,
        comparison: result.comparison,
      },
    }
  } catch (err) {
    messages[msgIdx] = { type: 'bot', mode: 'error', error: err.message || String(err) }
  }
}

async function handleReset(msgIdx) {
  const msg = messages[msgIdx]
  if (!msg || msg.mode !== 'confirm') return

  messages[msgIdx] = { ...msg, resetting: true }

  try {
    const parseResult = await parseQuery(msg.originalText)
    if (parseResult.error) {
      messages[msgIdx] = { type: 'bot', mode: 'error', error: parseResult.error }
      return
    }
    messages[msgIdx] = {
      type: 'bot',
      mode: 'confirm',
      params: parseResult.params,
      pipeline: parseResult.pipeline,
      originalText: msg.originalText,
      querying: false,
      resetting: false,
    }
  } catch (err) {
    messages[msgIdx] = { type: 'bot', mode: 'error', error: err.message || String(err) }
  }
}
</script>

<template>
  <NConfigProvider :locale="zhCN" :date-locale="dateZhCN">
    <NMessageProvider>
      <NLayout style="height: 100vh; max-width: 900px; margin: 0 auto;">
        <StatusHeader :status="connectionStatus" />
        <MessageArea
          :messages="messages"
          @confirm="handleConfirm"
          @reset="handleReset"
        />
        <InputArea
          ref="inputAreaRef"
          @send="handleSend"
        />
      </NLayout>
    </NMessageProvider>
  </NConfigProvider>
</template>

<style>
* { margin: 0; padding: 0; box-sizing: border-box; }
html, body { height: 100%; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }
#app { height: 100%; }
</style>
