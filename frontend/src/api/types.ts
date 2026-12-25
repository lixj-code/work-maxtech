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
  options: z.array(z.string()).default([]),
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
  outputs_dir: z.string().optional(),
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

/** 兼容 workspace 为字符串（契约简化形态）或对象（后端当前形态） */
export function resolveWorkspaceRoot(config: AppConfig): string {
  return typeof config.workspace === 'string' ? config.workspace : config.workspace.root
}
