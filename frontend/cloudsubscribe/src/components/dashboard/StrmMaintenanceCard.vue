<template>
  <v-card :flat="cardFlat" class="dashboard-card strm-maintenance-card">
    <v-card-item class="dashboard-header">
      <template #prepend>
        <v-avatar color="teal-darken-1" variant="tonal" size="36">
          <v-icon icon="mdi-file-link-outline" size="20" />
        </v-avatar>
      </template>
      <v-card-title class="dashboard-title">STRM 维护</v-card-title>
      <v-card-subtitle>
        按网盘目录预检并重建播放文件；可修复旧路由链接、补齐缺失 NFO
      </v-card-subtitle>
    </v-card-item>

    <v-card-text class="dashboard-body">
      <v-row dense>
        <v-col cols="12" md="3">
          <v-select
            v-model="driveKey"
            :items="driveItems"
            item-title="title"
            item-value="value"
            label="目标网盘"
            density="compact"
            variant="outlined"
            hide-details
            :disabled="busy"
            @update:model-value="onDriveChange" />
        </v-col>
        <v-col cols="12" md="5">
          <v-text-field
            v-model="cloudPath"
            label="网盘目录"
            placeholder="例如 /nas媒体库/电视剧/欧美剧/某剧 (2026)/Season 1"
            density="compact"
            variant="outlined"
            hide-details
            :disabled="busy"
            :messages="pathHint" />
        </v-col>
        <v-col cols="6" md="2">
          <v-select
            v-model="overwrite"
            :items="overwriteItems"
            item-title="title"
            item-value="value"
            label="覆盖策略"
            density="compact"
            variant="outlined"
            hide-details
            :disabled="busy" />
        </v-col>
        <v-col cols="6" md="2">
          <v-text-field
            v-model.number="limit"
            label="数量上限"
            type="number"
            min="1"
            density="compact"
            variant="outlined"
            hide-details
            :disabled="busy" />
        </v-col>
      </v-row>

      <div class="d-flex align-center flex-wrap ga-3 mt-3">
        <v-switch
          v-model="recursive"
          label="递归子目录"
          color="primary"
          density="compact"
          hide-details
          :disabled="busy"
          class="strm-switch" />
        <v-spacer />
        <v-btn
          variant="tonal"
          color="primary"
          prepend-icon="mdi-magnify-scan"
          size="small"
          :loading="scanning"
          :disabled="busy || !cloudPath"
          @click="runScan">
          预检
        </v-btn>
        <v-btn
          color="primary"
          prepend-icon="mdi-hammer-wrench"
          size="small"
          :loading="rebuilding"
          :disabled="busy || !cloudPath"
          @click="runRebuild">
          执行重建
        </v-btn>
      </div>

      <v-alert
        v-if="message"
        :type="messageType"
        variant="tonal"
        density="compact"
        class="text-caption mt-3">
        {{ message }}
      </v-alert>

      <div v-if="stats" class="strm-stats mt-3">
        <v-chip
          v-for="item in statChips"
          :key="item.label"
          size="x-small"
          variant="tonal"
          :color="item.color"
          class="mr-2 mb-1">
          {{ item.label }} {{ item.value }}
        </v-chip>
        <div v-if="truncated" class="text-caption text-warning mt-1">
          已达到数量上限，目录可能未扫描完，建议提高上限后重跑。
        </div>
        <div v-if="failedDirectories.length" class="text-caption text-error mt-1">
          读取失败目录：{{ failedDirectories.slice(0, 3).join("、") }}
          {{ failedDirectories.length > 3 ? ` 等 ${failedDirectories.length} 个` : "" }}
        </div>
      </div>
    </v-card-text>
  </v-card>
</template>

<script setup>
import { computed, onMounted, ref } from "vue"

const props = defineProps({
  api: { type: Object, required: true },
  cloudDrives: { type: Array, default: () => [] },
  defaultDriveKey: { type: String, default: "" },
  cardFlat: { type: Boolean, default: false },
})

const driveKey = ref(props.defaultDriveKey || "quark")
const cloudPath = ref("")
const recursive = ref(true)
const overwrite = ref("stale")
const limit = ref(5000)
const scanning = ref(false)
const rebuilding = ref(false)
const message = ref("")
const messageType = ref("info")
const stats = ref(null)

const busy = computed(() => scanning.value || rebuilding.value)

const localDrives = ref([])

const driveItems = computed(() => {
  const source = props.cloudDrives?.length ? props.cloudDrives : localDrives.value
  const merged = []
  for (const item of source || []) {
    if (item?.value && !merged.some((m) => m.value === item.value)) {
      merged.push({ title: item.title || item.value, value: item.value })
    }
  }
  // STRM 重建接口按 drive_key 直连对应网盘，不限于「已启用」列表；
  // 确保 115 与夸克始终可被选中，避免修复旧路由链接时无盘可选。
  for (const fallback of [
    { title: "夸克网盘", value: "quark" },
    { title: "115网盘", value: "115" },
  ]) {
    if (!merged.some((m) => m.value === fallback.value)) merged.push(fallback)
  }
  return merged
})

onMounted(async () => {
  if (props.cloudDrives?.length) return
  try {
    const res = await props.api.config.uiOptions("subscriptions")
    const drives = res?.data?.cloud_drives
    localDrives.value = Array.isArray(drives) ? drives : []
    const names = localDrives.value.map((item) => item.value)
    if (!names.includes(driveKey.value) && names.length) {
      driveKey.value = names.includes("quark") ? "quark" : names[0]
    }
  } catch (error) {
    localDrives.value = []
  }
})

const overwriteItems = [
  { title: "仅过期", value: "stale" },
  { title: "仅缺失", value: "missing" },
  { title: "全部重写", value: "all" },
]

const pathHint = computed(() =>
  driveKey.value === "quark"
    ? "夸克目录必须位于已配置的媒体库根路径下"
    : "目录需位于该网盘的媒体库根路径下",
)

const truncated = computed(() => Boolean(stats.value?.truncated))
const failedDirectories = computed(() => {
  const value = stats.value?.failed_directories
  return Array.isArray(value) ? value : []
})

const statChips = computed(() => {
  const data = stats.value
  if (!data) return []
  return [
    { label: "扫描", value: data.scanned ?? 0, color: "primary" },
    { label: "缺失", value: data.missing ?? 0, color: "warning" },
    { label: "空文件", value: data.empty ?? 0, color: "deep-orange" },
    { label: "过期", value: data.stale ?? 0, color: "info" },
    { label: "正常", value: data.ok ?? 0, color: "success" },
    { label: "待写入", value: data.pending ?? 0, color: "teal" },
    { label: "失败", value: data.failed ?? 0, color: "error" },
    { label: "补 NFO", value: data.metadata_created ?? 0, color: "teal-darken-1" },
  ].filter((item) => item.value !== 0 || ["扫描", "待写入"].includes(item.label))
})

function onDriveChange() {
  stats.value = null
  message.value = ""
}

function payload() {
  return {
    cloud_path: cloudPath.value.trim(),
    drive_key: driveKey.value,
    recursive: recursive.value,
    overwrite: overwrite.value,
    limit: Number(limit.value) || 5000,
  }
}

async function runScan() {
  if (busy.value) return
  scanning.value = true
  message.value = ""
  try {
    const res = await props.api.strm.scan(payload())
    stats.value = res?.data || null
    message.value = res?.message || "预检完成"
    messageType.value = res?.success ? "info" : "error"
  } catch (error) {
    message.value = error?.message || "预检失败"
    messageType.value = "error"
  } finally {
    scanning.value = false
  }
}

async function runRebuild() {
  if (busy.value) return
  rebuilding.value = true
  message.value = ""
  try {
    const res = await props.api.strm.rebuild(payload())
    stats.value = res?.data || null
    message.value = res?.message || "重建完成"
    messageType.value = res?.success ? "success" : "error"
  } catch (error) {
    message.value = error?.message || "重建失败"
    messageType.value = "error"
  } finally {
    rebuilding.value = false
  }
}
</script>

<style scoped>
.strm-maintenance-card {
  margin-top: 12px;
}

.strm-stats {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
}

.strm-switch {
  flex: 0 0 auto;
}
</style>
