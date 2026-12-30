import type {
  AppConfig,
  AppSpec,
  Artifact,
  DocContent,
  FsEntry,
  FsList,
  Health,
  InputScan,
  Preflight,
  Run,
  RunLog,
  RunStage,
  TidyResponse,
  UploadedFile,
  UploadResponse,
  WorkspaceInfo,
} from './types'

/**
 * 离线/后端未就绪时的内置 mock 数据。
 * 两个应用（relation_table、three_in_one）的字段均按老项目 web/apps 下真实 spec 手抄，
 * 仅用于前端独立跑起来看效果，不代表后端实时状态。
 */

const MOCK_APPS: AppSpec[] = [
  {
    id: 'relation_table',
    name: '关系表',
    tagline: '把领星导出的源表合成一张统一关系表,并补全 MSKU 汇总',
    description:
      '把「工作目录\\关系表」里的 5 条来源定义(领星 5 条,合并成 4 个分组)按文件名自动识别、清洗、去重,每个分组出一张明细表 + 一张以「店铺+站点+MSKU」为主键的最终结果表。\n\n' +
      '**要求**:源表放工作目录下的「关系表」子目录即可,按文件名识别来源(`Listing*.xlsx`、`产品表现MSKU*.xlsx` 等);缺哪类来源就跳过哪类,不会报错。支持 **.xlsx / .xls / .csv**。\n\n' +
      '**输出**:`relation_table-YYYY.MM.DD.xlsx`,第一张是 `MSKU汇总`(店铺&MSKU 站点&MSKU 店铺 站点 ASIN MSKU SKU SPU 品类 品牌),之后每个分组一张明细(店铺&MSKU 站点&MSKU 来源 + 8 个数据列);前两列是以 `|` 拼接的组合键,方便在 Excel 里做 VLOOKUP。',
    icon: 'table',
    order: 1,
    category: '数据处理',
    template: 'merge',
    slots: [
      {
        id: 'input_dir',
        label: '输入目录',
        kind: 'folder',
        required: true,
        default: null,
        placeholder: 'D:\\待整理\\7\\关系表',
        hint: '默认是工作目录下的「关系表」子目录;源表放这里,按文件名自动识别 4 类来源',
        accept: ['.xlsx', '.xls', '.csv'],
        patterns: [],
        multiple: false,
        min_files: null,
        max_files: null,
        alternatives: [],
        input_modes: ['upload_folder', 'upload_files', 'path'],
        options: [],
      },
    ],
    outputs: [
      {
        id: 'result',
        label: '统一关系表',
        filename_pattern: 'relation_table-{date}.xlsx',
        description:
          'MSKU汇总(店铺&MSKU 站点&MSKU + 8 个数据列) + 各分组明细(店铺&MSKU 站点&MSKU 来源 + 8 个数据列)',
        kind: 'result',
      },
    ],
    stages: [
      { id: 'locate', label: '查找输入文件', weight: 5 },
      { id: 'read_sources', label: '读取各来源', weight: 55 },
      { id: 'clean', label: '分组清洗去重', weight: 15 },
      { id: 'summary', label: 'MSKU 汇总', weight: 15 },
      { id: 'write', label: '写出结果文件', weight: 10 },
    ],
    data_sources: [
      {
        name: 'Listing',
        channel: '领星',
        patterns: ['Listing*.xlsx'],
        mapping: {
          店铺: '店铺',
          站点: '国家',
          ASIN: 'ASIN',
          MSKU: 'MSKU',
          SKU: 'SKU',
          SPU: 'SPU',
          品类: '分类',
          品牌: '亚马逊品牌',
        },
        sheet: '',
        all_sheets: false,
        latest: false,
        required: false,
        export_hint: '领星 → 销售 → Listing → 导出 Excel(全字段)',
        note: '领星原始 Listing,字段最全;同一天多份全读',
      },
      {
        name: '销量统计',
        channel: '领星',
        patterns: ['销量统计-MSKU-分表显示*.xlsx', '销量统计-MSKU-分列显示*.xlsx'],
        mapping: {
          店铺: '店铺',
          站点: '国家',
          ASIN: 'ASIN',
          MSKU: 'MSKU',
          SKU: 'SKU',
          SPU: null,
          品类: '一级分类',
          品牌: '品牌',
        },
        sheet: '',
        all_sheets: false,
        latest: false,
        required: false,
        export_hint: '领星 → 销售 → 销量统计 → 按 MSKU 统计 → 导出(分表/分列都行)',
        note: '只用来补 品类/品牌,ASIN/MSKU 冲突时以 Listing 为准',
      },
      {
        name: '产品表现',
        channel: '领星',
        patterns: ['产品表现MSKU*.xlsx', '产品表现 MSKU*.xlsx'],
        mapping: {
          店铺: '店铺',
          站点: '国家',
          ASIN: 'ASIN',
          MSKU: 'MSKU',
          SKU: 'SKU',
          SPU: 'SPU',
          品类: '一级分类',
          品牌: '品牌',
        },
        sheet: '',
        all_sheets: false,
        latest: false,
        required: false,
        export_hint: '领星 → 销售 → 产品表现 → MSKU 维度 → 导出',
        note: '领星来源,带 SPU',
      },
      {
        name: '库存状况报告',
        channel: '领星',
        patterns: ['fba_inventory*.xlsx'],
        mapping: {
          店铺: '店铺',
          站点: '站点',
          ASIN: 'asin',
          MSKU: 'sku',
          SKU: null,
          SPU: null,
          品类: null,
          品牌: null,
        },
        sheet: '',
        all_sheets: false,
        latest: false,
        required: false,
        export_hint:
          '亚马逊后台导出原始报告(.txt) → 「库存状况报告」应用按站点合并成 fba_inventory <站点> <日期>.xlsx → 手动放进关系表目录',
        note: '亚马逊原报告合并产物(手动放入);第一列「文件名」解析店铺/站点(AME-US-NA→AME-US/US);sku=MSKU,asin=ASIN',
      },
    ],
    run_actions: [],
    input_folder: '关系表',
    primary_slot: 'input_dir',
    output_dir_name: '关系表',
    tidy_patterns: [
      'Listing*.xlsx',
      '销量统计-MSKU-分表显示*.xlsx',
      '销量统计-MSKU-分列显示*.xlsx',
      '产品表现MSKU*.xlsx',
      '产品表现 MSKU*.xlsx',
      'fba_inventory*.xlsx',
    ],
    docs: {
      guide_status: 'placeholder',
      guide_url: '/docs/relation_table',
      input_example: {
        slot_values: { input_dir: 'D:\\待整理\\7' },
        files: [
          { name: 'Listing20261123-*.xlsx', source: '领星 / Listing', note: '多文件全读,字段最全' },
          { name: '*销量统计-MSKU*.xlsx', source: '领星 / 销量统计', note: '分表 / 分列两种' },
          { name: '产品表现MSKU*.xlsx', source: '领星 / 产品表现', note: '含 SPU' },
          {
            name: 'fba_inventory*.xlsx',
            source: '领星 / 库存状况报告',
            note: '库存状况报告应用产物,手动放入',
          },
        ],
        note: '4 类来源都可选;缺哪个跳过哪个。同目录混入的无关文件不会被读',
      },
      output_example: {
        artifacts: [
          {
            filename: 'relation_table-2026.12.01.xlsx',
            description: 'MSKU汇总 + 各分组明细',
            sheets: [
              {
                name: 'MSKU汇总',
                columns: [
                  '店铺&MSKU',
                  '站点&MSKU',
                  '店铺',
                  '站点',
                  'ASIN',
                  'MSKU',
                  'SKU',
                  'SPU',
                  '品类',
                  '品牌',
                ],
                sample_rows: [
                  [
                    'ProCase-US|PC-IP15-BK',
                    'US|PC-IP15-BK',
                    'ProCase-US',
                    'US',
                    'B0CXXXX1',
                    'PC-IP15-BK',
                    'PC-IP15-BK',
                    'SPU-IP15',
                    '手机壳',
                    'ProCase',
                  ],
                ],
                note: '主键 = 店铺+站点+MSKU,一个 MSKU 一行;完整行(店铺/站点/ASIN/MSKU 齐全)整行优先,其余列按优先级逐列补 + 按 MSKU/SKU/SPU 回查',
              },
              {
                name: 'Listing',
                columns: [
                  '店铺&MSKU',
                  '站点&MSKU',
                  '来源',
                  '店铺',
                  '站点',
                  'ASIN',
                  'MSKU',
                  'SKU',
                  'SPU',
                  '品类',
                  '品牌',
                ],
                sample_rows: [
                  [
                    'ProCase-US|PC-IP15-BK',
                    'US|PC-IP15-BK',
                    'Listing20261123-212474.xlsx',
                    'ProCase-US',
                    'US',
                    'B0CXXXX1',
                    'PC-IP15-BK',
                    'PC-IP15-BK',
                    'SPU-IP15',
                    '手机壳',
                    'ProCase',
                  ],
                ],
                note: 'sheet 名即分组;前两列是 `|` 拼接的组合键(任一为空则留空),分组内按 8 个数据列去重,「来源」记首条文件名',
              },
            ],
          },
        ],
        note: 'sheet 顺序固定(Listing → 销量统计 → 产品表现 → 库存状况报告),缺哪个分组就不出那张 sheet',
      },
    },
    typical: {
      last_elapsed_sec: null,
      last_rows: null,
      typical_elapsed_sec: null,
    },
  },
  {
    id: 'three_in_one',
    name: '三合一汇总',
    tagline: '把利润、销量、销额三张工作表按「站点+SPU」加总成一张',
    description:
      '读一个「三合一」工作簿里的 利润 / 销量 / 销额 三张工作表,按「站点+SPU」求和,输出一张汇总表(合计降序)。\n\n' +
      '**要求**:工作簿必须同时含这三张工作表,表头在第 1 行,第 8 列起是数据列;「利润」按绝对值参与汇总。\n\n' +
      '**不支持 csv**:一个 csv 只有一张表,装不下三张工作表,请用 xlsx 或 xls。',
    icon: 'merge',
    order: 3,
    category: '数据处理',
    template: 'merge',
    slots: [
      {
        id: 'source_file',
        label: '三合一文件',
        kind: 'file',
        required: false,
        default: null,
        placeholder: 'D:\\待整理\\7\\三合一-2026-11.xlsx',
        hint: '直接指定具体文件(必须放在输入目录里),填了就不用管下面的文件夹',
        accept: ['.xlsx', '.xls'],
        patterns: [],
        multiple: false,
        min_files: null,
        max_files: null,
        alternatives: ['input_dir'],
        input_modes: ['upload_folder', 'upload_files', 'path'],
        options: [],
      },
      {
        id: 'input_dir',
        label: '输入目录',
        kind: 'folder',
        required: false,
        default: null,
        placeholder: 'D:\\待整理\\7',
        hint: '不指定文件时,目录里只能有一份「三合一-*.xlsx」;多份请指定,不按修改时间挑',
        accept: ['.xlsx', '.xls', '.csv'],
        patterns: [],
        multiple: false,
        min_files: null,
        max_files: null,
        alternatives: ['source_file'],
        input_modes: ['upload_folder', 'upload_files', 'path'],
        options: [],
      },
    ],
    outputs: [
      {
        id: 'result',
        label: '汇总结果',
        filename_pattern: '{stem}-合并结果.xlsx',
        description: '一张表:站点、SPU、各数据列合计,按合计降序',
        kind: 'result',
      },
    ],
    stages: [
      { id: 'read', label: '打开并校验工作簿', weight: 10 },
      { id: 'merge', label: '三表汇总', weight: 75 },
      { id: 'write', label: '写出结果文件', weight: 15 },
    ],
    data_sources: [
      {
        name: '利润',
        channel: '三合一工作簿',
        patterns: ['三合一-*.xlsx'],
        mapping: { 站点: '站点', SPU: 'SPU', 数据列: '第 8 列起全部列' },
        sheet: '利润',
        all_sheets: false,
        latest: false,
        required: true,
        export_hint: '后台「站点+SPU 汇总」导出,一个工作簿里放 利润 / 销量 / 销额 三张工作表',
        note: '利润按绝对值参与汇总',
      },
      {
        name: '销量',
        channel: '三合一工作簿',
        patterns: ['三合一-*.xlsx'],
        mapping: { 站点: '站点', SPU: 'SPU', 数据列: '第 8 列起全部列' },
        sheet: '销量',
        all_sheets: false,
        latest: false,
        required: true,
        export_hint: '后台「站点+SPU 汇总」导出,一个工作簿里放 利润 / 销量 / 销额 三张工作表',
        note: '按 站点+SPU 直接加总',
      },
      {
        name: '销额',
        channel: '三合一工作簿',
        patterns: ['三合一-*.xlsx'],
        mapping: { 站点: '站点', SPU: 'SPU', 数据列: '第 8 列起全部列' },
        sheet: '销额',
        all_sheets: false,
        latest: false,
        required: true,
        export_hint: '后台「站点+SPU 汇总」导出,一个工作簿里放 利润 / 销量 / 销额 三张工作表',
        note: '按 站点+SPU 直接加总',
      },
    ],
    run_actions: [],
    input_folder: '三合一合并',
    primary_slot: 'input_dir',
    output_dir_name: '三合一合并',
    tidy_patterns: ['三合一-*.xlsx'],
    docs: {
      guide_status: 'placeholder',
      guide_url: '/docs/three_in_one',
      input_example: {
        slot_values: {
          source_file: 'D:\\待整理\\7\\三合一-2026-11.xlsx',
          input_dir: null,
        },
        files: [
          {
            name: '三合一-2026-11.xlsx',
            source: '三合一文件',
            note: '需含 利润/销量/销额 三张表',
          },
        ],
        note: '也可以只填文件夹;目录里只留一份,多份需指定',
      },
      output_example: {
        artifacts: [
          {
            filename: '三合一-2026-11-合并结果.xlsx',
            description: '单表汇总',
            sheets: [
              {
                name: '站点SPU汇总',
                columns: ['站点', 'SPU', '利润', '销量', '销额'],
                sample_rows: [['US', 'SPU-IP15', 128340.5, 1860, 98234]],
                note: '按合计降序,利润取绝对值',
              },
            ],
          },
        ],
        note: '行数 = 站点 × SPU 去重组合数',
      },
    },
    typical: {
      last_elapsed_sec: null,
      last_rows: null,
      typical_elapsed_sec: null,
    },
  },
  {
    id: 'file_only',
    name: '单文件快检',
    tagline: '只选一个表格文件，直接检查并产出结果',
    description:
      '仅用于验证 AppSpec 的 file 槽位：换一个后端 AppSpec，前端无需改动即可出页和运行。',
    icon: 'file',
    order: 90,
    category: '测试应用',
    template: 'merge',
    slots: [
      {
        id: 'source_file',
        label: '源文件',
        kind: 'file',
        required: true,
        default: null,
        placeholder: 'D:\\待整理\\7\\待检查.xlsx',
        hint: '支持 xlsx 或 csv',
        accept: ['.xlsx', '.csv'],
        patterns: [],
        multiple: false,
        min_files: null,
        max_files: null,
        alternatives: [],
        input_modes: ['upload_files', 'path'],
        options: [],
      },
    ],
    outputs: [
      {
        id: 'result',
        label: '检查结果',
        filename_pattern: 'file_check-{date}.xlsx',
        description: '文件行数、列名与基础校验结果',
        kind: 'result',
      },
    ],
    stages: [{ id: 'check', label: '检查并输出', weight: 100 }],
    data_sources: [
      {
        name: '待检查表',
        channel: '本地文件',
        patterns: ['*.xlsx', '*.csv'],
        mapping: { 字段: '自动识别表头' },
        sheet: '全部',
        all_sheets: true,
        latest: false,
        required: true,
        export_hint: '上传或填写一个 xlsx / csv 文件',
        note: '',
      },
    ],
    run_actions: [],
    input_folder: '单文件快检',
    primary_slot: 'source_file',
    output_dir_name: '单文件快检',
    tidy_patterns: ['*.xlsx', '*.csv'],
    docs: {},
  },
  {
    id: 'all_slots',
    name: '七类槽位演示',
    tagline: '一次验证目录、文件、多文件、文本、数字、开关和下拉选择',
    description: '每个槽位都带有真实约束，用于验证 AppSpec 驱动和前端校验。',
    icon: 'sliders',
    order: 91,
    category: '测试应用',
    template: 'merge',
    slots: [
      {
        id: 'folder',
        label: '输入目录',
        kind: 'folder',
        required: true,
        placeholder: 'D:\\待整理\\7',
        hint: '目录内文件需为表格',
        accept: ['.xlsx', '.csv'],
        patterns: ['*.xlsx', '*.csv'],
        multiple: false,
        min_files: 1,
        max_files: 20,
        alternatives: [],
        input_modes: ['upload_folder', 'path'],
        options: [],
      },
      {
        id: 'file',
        label: '单个文件',
        kind: 'file',
        required: true,
        placeholder: 'D:\\待整理\\7\\主表.xlsx',
        hint: '只接受 xlsx',
        accept: ['.xlsx'],
        patterns: ['主表*.xlsx'],
        multiple: false,
        min_files: null,
        max_files: null,
        alternatives: [],
        input_modes: ['upload_files', 'path'],
        options: [],
      },
      {
        id: 'files',
        label: '多个文件',
        kind: 'files',
        required: true,
        placeholder: '选择 2–3 个 csv',
        hint: '至少 2 个，最多 3 个',
        accept: ['.csv'],
        patterns: ['明细*.csv'],
        multiple: true,
        min_files: 2,
        max_files: 3,
        alternatives: [],
        input_modes: ['upload_files', 'path'],
        options: [],
      },
      {
        id: 'note',
        label: '任务说明',
        kind: 'text',
        required: true,
        placeholder: '至少输入 2 个字',
        hint: '文本会随任务记录保存',
        accept: [],
        patterns: [],
        multiple: false,
        min_files: null,
        max_files: null,
        alternatives: [],
        input_modes: [],
        options: [],
      },
      {
        id: 'limit',
        label: '处理数量',
        kind: 'number',
        required: true,
        default: 2,
        hint: '范围 1–4',
        accept: [],
        patterns: [],
        multiple: false,
        min_files: null,
        max_files: null,
        alternatives: [],
        input_modes: [],
        options: [],
        min: 1,
        max: 4,
        step: 1,
      },
      {
        id: 'keep_source',
        label: '保留源文件',
        kind: 'switch',
        required: false,
        default: true,
        hint: '关闭后仅保留结果',
        accept: [],
        patterns: [],
        multiple: false,
        min_files: null,
        max_files: null,
        alternatives: [],
        input_modes: [],
        options: [],
      },
      {
        id: 'mode',
        label: '汇总方式',
        kind: 'select',
        required: true,
        default: '按站点',
        hint: '决定输出表的分组字段',
        accept: [],
        patterns: [],
        multiple: false,
        min_files: null,
        max_files: null,
        alternatives: [],
        input_modes: [],
        options: ['按站点', '按 MSKU', '按店铺'],
      },
    ],
    outputs: [
      {
        id: 'result',
        label: '汇总结果',
        filename_pattern: 'all_slots-{date}.xlsx',
        description: '汇总表 + 校验日志',
        kind: 'result',
      },
    ],
    stages: [
      { id: 'validate', label: '校验输入', weight: 30 },
      { id: 'merge', label: '合并数据', weight: 50 },
      { id: 'write', label: '写出结果', weight: 20 },
    ],
    data_sources: [
      {
        name: '主表',
        channel: '本地文件',
        patterns: ['主表*.xlsx'],
        mapping: { 站点: '站点', MSKU: 'MSKU', 数值: '数值列' },
        sheet: 'Sheet1',
        all_sheets: false,
        latest: true,
        required: true,
        export_hint: '',
        note: '',
      },
      {
        name: '明细表',
        channel: '本地文件',
        patterns: ['明细*.csv'],
        mapping: { 站点: '站点', MSKU: 'MSKU', 数量: '数量' },
        sheet: '',
        all_sheets: false,
        latest: false,
        required: true,
        export_hint: '',
        note: '2–3 个文件一起汇总',
      },
    ],
    run_actions: [],
    input_folder: '七类槽位',
    primary_slot: 'folder',
    output_dir_name: '七类槽位',
    tidy_patterns: ['主表*.xlsx', '明细*.csv'],
    docs: {
      guide_status: 'placeholder',
      guide_url: '/docs/all_slots',
      input_example: {
        files: [
          { name: '主表-12月.xlsx', note: '单文件槽位' },
          { name: '明细-01.csv', note: '多文件槽位 1/2' },
          { name: '明细-02.csv', note: '多文件槽位 2/2' },
        ],
        note: '目录与单文件也可直接填写本机路径。',
      },
      output_example: {
        artifacts: [
          {
            filename: 'all_slots-2026.12.25.xlsx',
            sheets: [{ name: '汇总', columns: ['站点', 'MSKU', '数量'] }],
          },
        ],
      },
    },
  },
]

const MOCK_CONFIG: AppConfig = {
  version: '1.0.0-mock',
  port: 8000,
  input_root: 'D:\\待整理\\7',
  output_root: 'D:\\待整理\\7\\outputs',
  max_concurrent: 2,
  upload_limits: {
    max_file_bytes: 200 * 1024 * 1024,
    max_batch_bytes: 1024 * 1024 * 1024,
    max_files: 50,
    expire_hours: 24,
  },
  upload_max_file_bytes: 200 * 1024 * 1024,
  upload_max_batch_bytes: 1024 * 1024 * 1024,
  upload_expire_hours: 24,
  counts: { running: 0, queued: 0 },
  workspace: {
    root: 'D:\\待整理\\7',
    input_dirs: [
      { folder: '关系表', exists: true },
      { folder: '三合一合并', exists: false },
      { folder: '单文件快检', exists: false },
      { folder: '七类槽位', exists: false },
    ],
    recent_roots: ['D:\\待整理\\7', 'E:\\MaxTech\\工作目录'],
    exists: true,
    dirs: [
      { folder: '关系表', exists: true },
      { folder: '三合一合并', exists: false },
    ],
    outputs_dir: 'D:\\待整理\\7\\outputs',
    siblings: [],
    recent: [],
  },
}

const MOCK_HEALTH: Health = {
  status: 'ok',
  version: '1.0.0-mock',
  pid: 12345,
  port: 8000,
  uptime_sec: 0,
}

const MOCK_DELAY_MS = 300

function delay<T>(value: T): Promise<T> {
  return new Promise((resolve) => {
    setTimeout(() => resolve(structuredClone(value)), MOCK_DELAY_MS)
  })
}

export function getMockApps(): Promise<AppSpec[]> {
  return delay(MOCK_APPS)
}

export function getMockApp(id: string): Promise<AppSpec | undefined> {
  return delay(MOCK_APPS.find((app) => app.id === id))
}

export function getMockConfig(): Promise<AppConfig> {
  return delay(MOCK_CONFIG)
}

export function getMockHealth(): Promise<Health> {
  return delay(MOCK_HEALTH)
}

interface MockRunEntry {
  run: Run
  createdMs: number
  durationMs: number
  lastLogStep: number
  lastStageId: string | null
}

const mockRuns = new Map<string, MockRunEntry>()

function getWorkspaceObject(): WorkspaceInfo {
  if (typeof MOCK_CONFIG.workspace === 'string') {
    return { root: MOCK_CONFIG.workspace, input_dirs: [], outputs_dir: '', exists: true }
  }
  return MOCK_CONFIG.workspace
}

function joinPath(base: string, name: string): string {
  if (!base) return name
  const separator = base.includes('\\') ? '\\' : '/'
  return `${base.replace(/[\\/]+$/, '')}${separator}${name}`
}

function normalizeRun(run: Run): Run {
  if (run.recent_logs && (!run.logs || run.logs.length === 0)) {
    return { ...run, logs: run.recent_logs }
  }
  return run
}

function advanceMockRun(entry: MockRunEntry): Run {
  const { run } = entry
  if (['succeeded', 'failed', 'canceled', 'cancelled'].includes(run.status)) {
    return normalizeRun(structuredClone(run))
  }

  const elapsedMs = Math.max(0, Date.now() - entry.createdMs)
  const app = MOCK_APPS.find((item) => item.id === run.app_id)
  const stages: RunStage[] = (
    app?.stages.length ? app.stages : [{ id: 'work', label: '处理中', weight: 100 }]
  ).map((stage) => ({
    id: stage.id,
    label: stage.label,
    weight: stage.weight,
    status: 'pending',
    percent_in_stage: null,
    indeterminate: false,
    detail: null,
  }))

  if (elapsedMs < 600) {
    run.status = 'queued'
    run.progress = { percent: 0, stage_id: null, stage_label: '排队中', indeterminate: false }
    run.stages = stages
    return normalizeRun(structuredClone(run))
  }

  const percent = Math.min(100, Math.round(((elapsedMs - 600) / entry.durationMs) * 100))
  const totalWeight = stages.reduce((sum, stage) => sum + Math.max(stage.weight ?? 1, 0), 0) || 1
  let consumed = 0
  let currentIndex = stages.length - 1
  stages.forEach((stage, index) => {
    const weight = Math.max(stage.weight ?? 1, 0)
    const start = (consumed / totalWeight) * 100
    const end = ((consumed + weight) / totalWeight) * 100
    if (percent >= end) {
      stage.status = 'done'
      stage.percent_in_stage = 100
    } else if (percent >= start) {
      stage.status = 'running'
      stage.percent_in_stage = Math.round(((percent - start) / Math.max(end - start, 1)) * 100)
      currentIndex = index
    }
    consumed += weight
  })

  run.status = percent >= 100 ? 'succeeded' : 'running'
  run.started_at ??= new Date(entry.createdMs + 600).toISOString()
  run.progress = {
    percent,
    stage_id: stages[currentIndex]?.id ?? null,
    stage_label: percent >= 100 ? '已完成' : (stages[currentIndex]?.label ?? '处理中'),
    indeterminate: false,
  }
  run.stages = stages

  const logs: RunLog[] = run.logs ?? []
  const currentStage = stages[currentIndex]
  if (run.status === 'running' && currentStage && entry.lastStageId !== currentStage.id) {
    entry.lastStageId = currentStage.id
    logs.push({
      seq: logs.length + 1,
      ts: new Date().toISOString(),
      level: 'info',
      text: `${currentStage.label}…`,
    })
  }
  const logStep = Math.floor(elapsedMs / 1600)
  if (run.status === 'running' && logStep > entry.lastLogStep) {
    entry.lastLogStep = logStep
    logs.push({
      seq: logs.length + 1,
      ts: new Date().toISOString(),
      level: 'info',
      text: `已处理 ${percent}%${currentStage ? ` · ${currentStage.label}` : ''}`,
    })
  }

  if (run.status === 'succeeded') {
    const finishedAt = new Date(entry.createdMs + entry.durationMs + 600).toISOString()
    run.finished_at ??= finishedAt
    run.elapsed_sec = Math.round(entry.durationMs / 100) / 10
    run.logs = logs
    if (!logs.some((log) => log.text === '处理完成')) {
      logs.push({
        seq: logs.length + 1,
        ts: finishedAt,
        level: 'success',
        text: '处理完成',
      })
    }
    const appName = app?.name ?? run.app_name ?? run.app_id
    const filename = `${run.app_id}-${new Date().toISOString().slice(0, 10)}.xlsx`
    const outputDir =
      run.output_dir || joinPath(joinPath(getWorkspaceObject().root, 'outputs'), appName)
    const artifact: Artifact = {
      artifact_id: `${run.run_id}-result`,
      id: `${run.run_id}-result`,
      run_id: run.run_id,
      filename,
      path: joinPath(outputDir, filename),
      kind: 'result',
      size_bytes: 18432,
      description: app?.outputs[0]?.description ?? '处理结果',
      sheets: [],
      complete: true,
      created_at: finishedAt,
    }
    if (
      !(run.artifacts ?? []).some((item) => (item.artifact_id ?? item.id) === artifact.artifact_id)
    ) {
      run.artifacts = [...(run.artifacts ?? []), artifact]
    }
    run.artifact_count = run.artifacts?.length ?? 1
    run.output_dir = outputDir
    run.summary = { files: 1, rows: 128 }
  } else {
    run.logs = logs
  }

  return normalizeRun(structuredClone(run))
}

function slotIsFilled(value: unknown): boolean {
  if (value === null || value === undefined) return false
  if (typeof value === 'string') return value.trim().length > 0
  if (Array.isArray(value)) return value.length > 0
  return true
}

export async function mockPreflight(
  appId: string,
  inputs: Record<string, unknown>,
): Promise<Preflight> {
  const app = MOCK_APPS.find((item) => item.id === appId)
  if (!app) throw new Error('应用不存在')
  const checks = app.slots.map((slot) => {
    const filled = slotIsFilled(inputs[slot.id])
    const hasAlternative = slot.alternatives.some((id) => slotIsFilled(inputs[id]))
    const ok = !slot.required || filled || hasAlternative
    return {
      id: slot.id,
      slot_id: slot.id,
      label: slot.label,
      ok,
      status: ok ? 'ok' : 'error',
      message: ok ? '已就绪' : `请先选择「${slot.label}」`,
      files: [],
    }
  })
  const ok = checks.every((check) => check.ok)
  return delay({
    ok,
    checks,
    warnings: [],
    estimate: { files: app.slots.filter((slot) => inputs[slot.id]).length, rows: ok ? 128 : null },
    resolved: inputs,
    input_mode: app.slots[0]?.input_modes[0] ?? null,
  })
}

export async function mockStartRun(
  appId: string,
  inputs: Record<string, unknown>,
  options: Record<string, unknown> = {},
): Promise<Run> {
  const app = MOCK_APPS.find((item) => item.id === appId)
  if (!app) throw new Error('应用不存在')
  const id = `m_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`
  const now = Date.now()
  const workspace = getWorkspaceObject()
  const run: Run = {
    run_id: id,
    app_id: app.id,
    app_name: app.name,
    status: 'queued',
    created_at: new Date(now).toISOString(),
    started_at: null,
    finished_at: null,
    elapsed_sec: null,
    inputs,
    inputs_resolved: inputs,
    options,
    output_dir: joinPath(joinPath(workspace.root, 'outputs'), app.name),
    progress: { percent: 0, stage_id: null, stage_label: '排队中', indeterminate: false },
    stages: [],
    logs: [
      {
        seq: 1,
        ts: new Date(now).toISOString(),
        level: 'info',
        text: '任务已进入队列',
      },
    ],
    artifacts: [],
    artifact_count: 0,
    summary: {},
    warnings: [],
    error: null,
  }
  mockRuns.set(id, {
    run,
    createdMs: now,
    durationMs: 6500,
    lastLogStep: 0,
    lastStageId: null,
  })
  return delay(advanceMockRun(mockRuns.get(id)!))
}

export async function mockGetRun(id: string): Promise<Run | undefined> {
  const entry = mockRuns.get(id)
  if (!entry) return undefined
  return delay(advanceMockRun(entry))
}

function mockLocalDay(value?: string): string {
  if (!value) return ''
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return ''
  return `${parsed.getFullYear()}-${String(parsed.getMonth() + 1).padStart(2, '0')}-${String(
    parsed.getDate(),
  ).padStart(2, '0')}`
}

function matchesMockDateRange(run: Run, dateFrom?: string, dateTo?: string): boolean {
  if (!dateFrom && !dateTo) return true
  const day = mockLocalDay(run.created_at)
  if (!day) return false
  if (dateFrom && day < dateFrom) return false
  if (dateTo && day > dateTo) return false
  return true
}

export async function mockListRuns(
  filters: {
    app_id?: string
    status?: string
    date_from?: string
    date_to?: string
    limit?: number
  } = {},
): Promise<Run[]> {
  const runs = [...mockRuns.values()]
    .map((entry) => advanceMockRun(entry))
    .filter((run) => !filters.app_id || run.app_id === filters.app_id)
    .filter((run) => !filters.status || run.status === filters.status)
    .filter((run) => matchesMockDateRange(run, filters.date_from, filters.date_to))
    .sort((left, right) => (right.created_at ?? '').localeCompare(left.created_at ?? ''))
    .slice(0, filters.limit ?? 50)
  return delay(runs)
}

export async function mockCancelRun(id: string): Promise<{ cancelled: boolean }> {
  const entry = mockRuns.get(id)
  if (!entry) return delay({ cancelled: false })
  const current = advanceMockRun(entry)
  if (['queued', 'running'].includes(current.status)) {
    entry.run.status = 'cancelled'
    entry.run.finished_at = new Date().toISOString()
    entry.run.progress = {
      ...entry.run.progress,
      stage_label: '已取消',
      indeterminate: false,
    }
    entry.run.logs = [
      ...(entry.run.logs ?? []),
      {
        seq: (entry.run.logs?.length ?? 0) + 1,
        ts: new Date().toISOString(),
        level: 'warn',
        text: '任务已取消',
      },
    ]
    return delay({ cancelled: true })
  }
  return delay({ cancelled: false })
}

export async function mockClearRuns(): Promise<{ cleared: number }> {
  let cleared = 0
  for (const [id, entry] of mockRuns) {
    const run = advanceMockRun(entry)
    if (!['queued', 'running'].includes(run.status)) {
      mockRuns.delete(id)
      cleared += 1
    }
  }
  return delay({ cleared })
}

export async function mockOpenOutput(id: string): Promise<{ path: string }> {
  const entry = mockRuns.get(id)
  const path = entry?.run.output_dir || joinPath(getWorkspaceObject().root, 'outputs')
  return delay({ path })
}

export async function mockOpenArtifact(
  action: 'open' | 'reveal',
  id: string,
): Promise<{ ok: boolean }> {
  for (const entry of mockRuns.values()) {
    const artifact = (entry.run.artifacts ?? []).find(
      (item) => (item.artifact_id ?? item.id) === id,
    )
    if (artifact) return delay({ ok: true, [action]: artifact.path } as { ok: boolean })
  }
  return delay({ ok: true })
}

export async function mockGetWorkspace(): Promise<WorkspaceInfo> {
  return delay(getWorkspaceObject())
}

export async function mockSetWorkspace(root: string): Promise<WorkspaceInfo> {
  const current = getWorkspaceObject()
  const next: WorkspaceInfo = {
    ...current,
    root,
    outputs_dir: joinPath(root, 'outputs'),
    exists: true,
    recent_roots: [root, ...(current.recent_roots ?? []).filter((item) => item !== root)].slice(
      0,
      5,
    ),
  }
  MOCK_CONFIG.workspace = next
  MOCK_CONFIG.input_root = root
  MOCK_CONFIG.output_root = next.outputs_dir
  return delay(next)
}

export async function mockListFs(path?: string): Promise<FsList> {
  const root = getWorkspaceObject().root
  const current = (path?.trim() || root).replace(/[\\/]+$/, '')
  const parentIndex = Math.max(current.lastIndexOf('\\'), current.lastIndexOf('/'))
  const parent = parentIndex > 0 ? current.slice(0, parentIndex) : null
  const dirs: FsEntry[] = ['关系表', '单文件快检', '七类槽位', 'outputs'].map((name) => ({
    name,
    path: joinPath(current, name),
    is_dir: true,
  }))
  const files: FsEntry[] = [
    {
      name: '主表-12月.xlsx',
      path: joinPath(current, '主表-12月.xlsx'),
      is_dir: false,
      size: 84210,
    },
    { name: '明细-01.csv', path: joinPath(current, '明细-01.csv'), is_dir: false, size: 18240 },
    { name: '明细-02.csv', path: joinPath(current, '明细-02.csv'), is_dir: false, size: 19420 },
  ]
  return delay({ path: current, parent, dirs, files })
}

export async function mockTidyWorkspace(): Promise<TidyResponse> {
  return delay({
    moved: [
      { file: '主表-12月.xlsx', to: '七类槽位' },
      { file: '三合一-2026-11.xlsx', to: '三合一合并' },
    ],
    skipped: [{ file: '说明.txt', reason: '没有匹配的应用规则' }],
  })
}

export async function mockInputScan(appId: string): Promise<InputScan> {
  const root = getWorkspaceObject().root
  const isSalesComparison = appId.startsWith('sales_comparison')
  const folder = isSalesComparison ? '销量对比' : ''
  const path = joinPath(root, folder)
  const relationSource = {
    name: '关系表',
    channel: '上游人工表',
    patterns: ['关系表-*.xlsx'],
    ready: false,
    count: 0,
    files: [],
  }
  const jijiaSource = {
    name: '销售表现',
    channel: '销售表现导出',
    patterns: ['*销售表现*MSKU*.xlsx'],
    ready: false,
    count: 0,
    files: [],
  }
  const lingxingSource = {
    name: '产品表现',
    channel: '产品表现导出',
    patterns: ['产品表现*MSKU*.xlsx'],
    ready: false,
    count: 0,
    files: [],
  }
  const sources = !isSalesComparison
    ? []
    : appId === 'sales_comparison_lingxing'
      ? [relationSource, lingxingSource]
      : appId === 'sales_comparison_jijia'
        ? [relationSource, jijiaSource]
        : [relationSource, jijiaSource, lingxingSource]
  return delay({
    app_id: appId,
    folder,
    workspace_root: root,
    path,
    exists: false,
    files: [],
    sources,
    warnings: [],
  })
}

export async function mockPatchConfig(patch: {
  concurrency?: number
  workspace_root?: string
}): Promise<AppConfig> {
  if (patch.concurrency !== undefined) MOCK_CONFIG.max_concurrent = patch.concurrency
  if (patch.workspace_root !== undefined) await mockSetWorkspace(patch.workspace_root)
  return delay(MOCK_CONFIG)
}

const MOCK_DOCS: Record<string, string> = {
  relation_table: `# 关系表

## 输入

把领星导出的源表放入输入目录，按文件名识别来源。

- \`Listing*.xlsx\`：店铺、站点、ASIN、MSKU 等主数据
- \`产品表现MSKU*.xlsx\`：补充 SPU、品类、品牌
- \`销量统计-MSKU-*.xlsx\`：补充品类与品牌
- \`fba_inventory*.xlsx\`：库存报告产物

## 输出

生成 \`relation_table-日期.xlsx\`，首张表为 **MSKU汇总**，其余为各来源明细。`,
  three_in_one: `# 三合一汇总

输入工作簿需包含 \`利润\`、\`销量\`、\`销额\` 三张工作表。按 **站点 + SPU** 汇总，利润取绝对值，结果按合计降序排列。`,
  all_slots: `# 七类槽位演示

本页用于验证 AppSpec 驱动：目录、单文件、多文件、文本、数字、开关、下拉选择均直接来自后端规格。`,
}

export async function mockGetDoc(id: string): Promise<DocContent | null> {
  const markdown = MOCK_DOCS[id]
  if (!markdown) return delay(null)
  return delay({ id, markdown })
}

export async function mockUpload(
  files: Array<{ name: string; relPath?: string; size: number }>,
  appId?: string,
  slotId?: string,
): Promise<UploadResponse> {
  const id = `u_${Date.now().toString(36)}`
  const uploaded: UploadedFile[] = files.map((file) => ({
    name: file.name,
    rel_path: file.relPath || file.name,
    size: file.size,
    size_bytes: file.size,
  }))
  return delay({
    upload_id: id,
    id,
    staging_dir: `mock://uploads/${appId ?? 'app'}/${slotId ?? 'slot'}/${id}`,
    file_count: files.length,
    total_bytes: files.reduce((sum, file) => sum + file.size, 0),
    expires_at: new Date(Date.now() + 24 * 3600 * 1000).toISOString(),
    files: uploaded,
    skipped: [],
    warnings: [],
  })
}

export async function mockDeleteUpload(): Promise<void> {
  await delay(undefined)
}

export async function mockShutdown(): Promise<{ ok: boolean }> {
  return delay({ ok: true })
}
