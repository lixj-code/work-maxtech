import { z } from 'zod'

/**
 * 后端契约 v1 的运行时 schema 与类型。
 *
 * 选择 zod 做运行时校验（README 有说明）：
 * - 真实 /api 返回的数据先过 schema，字段不匹配时由 API 层自动回退到 mock，避免页面白屏；
 * - 后端为了兼容会附带少量额外字段（如 docs.guide_status、typical、health.uptime_sec），
 *   因此统一使用 looseObject 保留未知字段，不因为多字段而校验失败。
 */

export const SlotKindSchema = z.enum([
  'folder',
  'file',
  'files',
  'text',
  'number',
  'switch',
  'select',
])
export type SlotKind = z.infer<typeof SlotKindSchema>

export const TemplateKindSchema = z.enum(['merge', 'download'])
export type TemplateKind = z.infer<typeof TemplateKindSchema>

export const SlotOptionSchema = z.union([
  z.string(),
  z.looseObject({
    label: z.string(),
    value: z.union([z.string(), z.number(), z.boolean()]),
  }),
])
export type SlotOption = z.infer<typeof SlotOptionSchema>

export const SlotSpecSchema = z.looseObject({
  id: z.string(),
  label: z.string(),
  kind: SlotKindSchema,
  required: z.boolean().default(false),
  default: z.unknown().optional(),
  placeholder: z.string().nullable().optional(),
  hint: z.string().nullable().optional(),
  accept: z.array(z.string()).default([]),
  patterns: z.array(z.string()).default([]),
  multiple: z.boolean().default(false),
  min_files: z.number().nullable().optional(),
  max_files: z.number().nullable().optional(),
  alternatives: z.array(z.string()).default([]),
  input_modes: z.array(z.string()).default([]),
  options: z.array(SlotOptionSchema).default([]),
  min: z.number().nullable().optional(),
  max: z.number().nullable().optional(),
  step: z.number().nullable().optional(),
})
export type SlotSpec = z.infer<typeof SlotSpecSchema>

export const StageSpecSchema = z.looseObject({
  id: z.string(),
  label: z.string(),
  weight: z.number(),
})
export type StageSpec = z.infer<typeof StageSpecSchema>

export const OutputSpecSchema = z.looseObject({
  id: z.string(),
  label: z.string(),
  filename_pattern: z.string(),
  description: z.string().default(''),
  kind: z.string().default('result'),
})
export type OutputSpec = z.infer<typeof OutputSpecSchema>

export const SourceSpecSchema = z.looseObject({
  name: z.string(),
  channel: z.string().default(''),
  patterns: z.array(z.string()).default([]),
  mapping: z.record(z.string(), z.string().nullable()).default({}),
  sheet: z.string().default(''),
  all_sheets: z.boolean().default(false),
  latest: z.boolean().default(false),
  required: z.boolean().default(false),
  export_hint: z.string().default(''),
  note: z.string().default(''),
})
export type SourceSpec = z.infer<typeof SourceSpecSchema>

export const RunActionSpecSchema = z.looseObject({
  id: z.string(),
  label: z.string(),
  hint: z.string().default(''),
})
export type RunActionSpec = z.infer<typeof RunActionSpecSchema>

export const DocsSchema = z.looseObject({
  guide_status: z.string().optional(),
  guide_url: z.string().optional(),
  input_example: z.unknown().optional(),
  output_example: z.unknown().optional(),
})
export type AppDocs = z.infer<typeof DocsSchema>

export const TypicalSchema = z.looseObject({
  last_elapsed_sec: z.number().nullable().optional(),
  last_rows: z.number().nullable().optional(),
  typical_elapsed_sec: z.number().nullable().optional(),
})
export type AppTypical = z.infer<typeof TypicalSchema>

export const AppSpecSchema = z.looseObject({
  id: z.string(),
  name: z.string(),
  tagline: z.string(),
  description: z.string(),
  icon: z.string(),
  order: z.number(),
  category: z.string().default('数据处理'),
  template: TemplateKindSchema.default('merge'),
  slots: z.array(SlotSpecSchema).default([]),
  outputs: z.array(OutputSpecSchema).default([]),
  stages: z.array(StageSpecSchema).default([]),
  data_sources: z.array(SourceSpecSchema).default([]),
  run_actions: z.array(RunActionSpecSchema).default([]),
  input_folder: z.string().default(''),
  primary_slot: z.string().default(''),
  output_dir_name: z.string().default(''),
  tidy_patterns: z.array(z.string()).default([]),
  docs: DocsSchema.default({}),
  /** /api/apps 列表额外附带的历史耗时信息 */
  typical: TypicalSchema.optional(),
})
export type AppSpec = z.infer<typeof AppSpecSchema>

export const AppsResponseSchema = z.looseObject({
  apps: z.array(AppSpecSchema),
})
export type AppsResponse = z.infer<typeof AppsResponseSchema>

export const WorkspaceDirSchema = z.looseObject({
  folder: z.string(),
  exists: z.boolean(),
})
export type WorkspaceDir = z.infer<typeof WorkspaceDirSchema>

export const WorkspaceInfoSchema = z.looseObject({
  root: z.string(),
  dirs: z.array(WorkspaceDirSchema).optional(),
  input_dirs: z.array(z.union([z.string(), WorkspaceDirSchema])).optional(),
  outputs_dir: z.string().optional(),
  recent_roots: z.array(z.string()).optional(),
  exists: z.boolean().optional(),
  siblings: z.array(z.unknown()).optional(),
  recent: z.array(z.unknown()).optional(),
})
export type WorkspaceInfo = z.infer<typeof WorkspaceInfoSchema>

export const UploadLimitsSchema = z.looseObject({
  max_file_bytes: z.number().nullable().optional(),
  max_batch_bytes: z.number().nullable().optional(),
  max_files: z.number().nullable().optional(),
  expire_hours: z.number().nullable().optional(),
})
export type UploadLimits = z.infer<typeof UploadLimitsSchema>

export const AppConfigSchema = z.looseObject({
  workspace: z.union([z.string(), WorkspaceInfoSchema]),
  max_concurrent: z.number(),
  upload_limits: UploadLimitsSchema.optional(),
  /* 以下为后端当前实际返回的扁平字段，保留以便页面渐进使用 */
  version: z.string().optional(),
  port: z.number().optional(),
  input_root: z.string().optional(),
  output_root: z.string().optional(),
  upload_max_file_bytes: z.number().nullable().optional(),
  upload_max_batch_bytes: z.number().nullable().optional(),
  upload_expire_hours: z.number().nullable().optional(),
  counts: z
    .looseObject({
      running: z.number().optional(),
      queued: z.number().optional(),
    })
    .optional(),
})
export type AppConfig = z.infer<typeof AppConfigSchema>

export const HealthSchema = z.looseObject({
  status: z.string(),
  pid: z.number().nullable().optional(),
  version: z.string().optional(),
  port: z.number().optional(),
  uptime_sec: z.number().optional(),
  started_at: z.string().optional(),
})
export type Health = z.infer<typeof HealthSchema>

export const RunStatusSchema = z.union([
  z.enum(['queued', 'running', 'succeeded', 'failed', 'canceled', 'cancelled']),
  z.string(),
])
export type RunStatus = z.infer<typeof RunStatusSchema>

export const RunProgressSchema = z.looseObject({
  percent: z.number().nullable().optional(),
  stage_id: z.string().nullable().optional(),
  stage_label: z.string().nullable().optional(),
  indeterminate: z.boolean().optional(),
})
export type RunProgress = z.infer<typeof RunProgressSchema>

export const RunStageSchema = z.looseObject({
  id: z.string(),
  label: z.string().default(''),
  weight: z.number().optional(),
  status: z.string().default('pending'),
  percent_in_stage: z.number().nullable().optional(),
  indeterminate: z.boolean().optional(),
  detail: z.string().nullable().optional(),
  items: z.unknown().optional(),
})
export type RunStage = z.infer<typeof RunStageSchema>

export const RunLogSchema = z.looseObject({
  seq: z.number().optional(),
  ts: z.string().optional(),
  level: z.string().default('info'),
  text: z.string(),
})
export type RunLog = z.infer<typeof RunLogSchema>

export const ArtifactSchema = z.looseObject({
  artifact_id: z.string().optional(),
  id: z.string().optional(),
  run_id: z.string().optional(),
  filename: z.string().default(''),
  path: z.string().default(''),
  kind: z.string().default('result'),
  size_bytes: z.number().nullable().optional(),
  description: z.string().optional(),
  sheets: z.array(z.unknown()).optional(),
  complete: z.boolean().optional(),
  created_at: z.string().nullable().optional(),
})
export type Artifact = z.infer<typeof ArtifactSchema>

export const RunErrorSchema = z.looseObject({
  code: z.string().optional(),
  message: z.string().default('处理失败'),
  detail: z.unknown().optional(),
})
export type RunError = z.infer<typeof RunErrorSchema>

export const RunSchema = z.looseObject({
  run_id: z.string(),
  app_id: z.string().default(''),
  app_name: z.string().default(''),
  status: RunStatusSchema.default('queued'),
  created_at: z.string().optional(),
  started_at: z.string().nullable().optional(),
  finished_at: z.string().nullable().optional(),
  elapsed_sec: z.number().nullable().optional(),
  inputs: z.record(z.string(), z.unknown()).optional(),
  inputs_resolved: z.record(z.string(), z.unknown()).optional(),
  options: z.record(z.string(), z.unknown()).optional(),
  output_dir: z.string().nullable().optional(),
  progress: RunProgressSchema.optional(),
  stages: z.array(RunStageSchema).optional(),
  logs: z.array(RunLogSchema).optional(),
  recent_logs: z.array(RunLogSchema).optional(),
  artifacts: z.array(ArtifactSchema).optional(),
  artifact_count: z.number().optional(),
  summary: z.unknown().optional(),
  warnings: z.array(z.unknown()).optional(),
  error: z.union([RunErrorSchema, z.string()]).nullable().optional(),
  /** 这条任务当前可执行的次要按钮(由后端 RunActionSpec.build 判定) */
  actions: z.array(RunActionSpecSchema).optional(),
})
export type Run = z.infer<typeof RunSchema>

export const PreviewFileSchema = z.looseObject({
  label: z.string().default(''),
  file: z.string().default(''),
  kind: z.string().default(''),
  window: z.string().default(''),
  sites: z.string().default(''),
})
export type PreviewFile = z.infer<typeof PreviewFileSchema>

export const PreviewGroupSchema = z.looseObject({
  id: z.string(),
  count: z.number().default(0),
  files: z.array(PreviewFileSchema).default([]),
})
export type PreviewGroup = z.infer<typeof PreviewGroupSchema>

export const PreviewResultSchema = z.looseObject({
  groups: z.array(PreviewGroupSchema).default([]),
  total: z.number().optional(),
  jobs: z.array(z.string()).optional(),
  sites: z.array(z.string()).optional(),
  sales_sites: z.array(z.string()).optional(),
})
export type PreviewResult = z.infer<typeof PreviewResultSchema>

export const RunsResponseSchema = z.looseObject({
  runs: z.array(RunSchema),
  total: z.number().optional(),
  limit: z.number().optional(),
  offset: z.number().optional(),
})
export type RunsResponse = z.infer<typeof RunsResponseSchema>

export const PreflightCheckSchema = z.looseObject({
  id: z.string().optional(),
  slot_id: z.string().optional(),
  label: z.string().default(''),
  ok: z.boolean().optional(),
  status: z.string().optional(),
  level: z.string().optional(),
  message: z.string().default(''),
  detail: z.string().nullable().optional(),
  files: z.array(z.unknown()).optional(),
  count: z.number().optional(),
})
export type PreflightCheck = z.infer<typeof PreflightCheckSchema>

export const PreflightSchema = z.looseObject({
  ok: z.boolean(),
  checks: z.array(PreflightCheckSchema).default([]),
  warnings: z.array(z.unknown()).default([]),
  estimate: z.unknown().optional(),
  resolved: z.record(z.string(), z.unknown()).default({}),
  input_mode: z.string().nullable().optional(),
})
export type Preflight = z.infer<typeof PreflightSchema>

export const StartRunResponseSchema = z.looseObject({
  run_id: z.string(),
  run: RunSchema.optional(),
})
export type StartRunResponse = z.infer<typeof StartRunResponseSchema>

export const DocContentSchema = z.looseObject({
  id: z.string(),
  markdown: z.string().default(''),
})
export type DocContent = z.infer<typeof DocContentSchema>

export const FsEntrySchema = z.union([
  z.string(),
  z.looseObject({
    name: z.string(),
    path: z.string().optional(),
    is_dir: z.boolean().optional(),
    size: z.number().optional(),
    size_bytes: z.number().optional(),
  }),
])
export type FsEntry = z.infer<typeof FsEntrySchema>

export const FsListSchema = z.looseObject({
  path: z.string().default(''),
  parent: z.string().nullable().optional(),
  dirs: z.array(FsEntrySchema).default([]),
  files: z.array(FsEntrySchema).default([]),
  entries: z.array(FsEntrySchema).optional(),
})
export type FsList = z.infer<typeof FsListSchema>

export const UploadedFileSchema = z.looseObject({
  name: z.string(),
  rel_path: z.string().optional(),
  size: z.number().optional(),
  size_bytes: z.number().optional(),
})
export type UploadedFile = z.infer<typeof UploadedFileSchema>

export const UploadSchema = z.looseObject({
  upload_id: z.string().optional(),
  id: z.string().optional(),
  staging_dir: z.string().optional(),
  name: z.string().optional(),
  file_count: z.number().optional(),
  total_bytes: z.number().optional(),
  size: z.number().optional(),
  expires_at: z.string().nullable().optional(),
  files: z.array(UploadedFileSchema).optional(),
  skipped: z.array(z.unknown()).optional(),
  warnings: z.array(z.unknown()).optional(),
})
export type Upload = z.infer<typeof UploadSchema>

export const UploadResponseSchema = z.looseObject({
  upload_id: z.string().optional(),
  id: z.string().optional(),
  uploads: z.array(UploadSchema).optional(),
  staging_dir: z.string().optional(),
  file_count: z.number().optional(),
  total_bytes: z.number().optional(),
  expires_at: z.string().nullable().optional(),
  files: z.array(UploadedFileSchema).optional(),
  skipped: z.array(z.unknown()).optional(),
  warnings: z.array(z.unknown()).optional(),
})
export type UploadResponse = z.infer<typeof UploadResponseSchema>

export const TidyResponseSchema = z.looseObject({
  moved: z.array(z.unknown()).default([]),
  skipped: z.array(z.unknown()).default([]),
})
export type TidyResponse = z.infer<typeof TidyResponseSchema>

export const InputScanSourceSchema = z.looseObject({
  name: z.string(),
  channel: z.string().default(''),
  patterns: z.array(z.string()).default([]),
  ready: z.boolean().default(false),
  count: z.number().default(0),
  files: z.array(z.string()).default([]),
})
export type InputScanSource = z.infer<typeof InputScanSourceSchema>

export const InputScanFileSchema = z.looseObject({
  name: z.string(),
  path: z.string().default(''),
  size_bytes: z.number().nullable().optional(),
  modified_at: z.string().nullable().optional(),
  sources: z.array(z.string()).default([]),
})
export type InputScanFile = z.infer<typeof InputScanFileSchema>

export const InputScanSchema = z.looseObject({
  app_id: z.string(),
  folder: z.string().default(''),
  workspace_root: z.string().default(''),
  path: z.string().default(''),
  exists: z.boolean().default(false),
  files: z.array(InputScanFileSchema).default([]),
  sources: z.array(InputScanSourceSchema).default([]),
  warnings: z.array(z.unknown()).default([]),
})
export type InputScan = z.infer<typeof InputScanSchema>

/** 兼容 workspace 为字符串（契约简化形态）或对象（后端当前形态） */
export function resolveWorkspaceRoot(config: AppConfig): string {
  return typeof config.workspace === 'string' ? config.workspace : config.workspace.root
}
