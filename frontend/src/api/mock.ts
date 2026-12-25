import type { AppConfig, AppSpec, Health } from './types'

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
