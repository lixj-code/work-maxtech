import { InlineText } from '@/components/InlineText'

type Block =
  | { type: 'heading'; level: number; text: string }
  | { type: 'paragraph'; text: string }
  | { type: 'list'; ordered: boolean; items: string[] }
  | { type: 'code'; text: string }
  | { type: 'quote'; text: string }
  | { type: 'table'; header: string[]; rows: string[][] }
  | { type: 'hr' }

const HEADING_PATTERN = /^(#{1,4})\s+(.*)$/
const UL_PATTERN = /^\s*[-*+]\s+(.*)$/
const OL_PATTERN = /^\s*\d+[.)]\s+(.*)$/
const HR_PATTERN = /^\s*(-{3,}|\*{3,}|_{3,})\s*$/
const TABLE_SEPARATOR_PATTERN = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/

function splitTableRow(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((cell) => cell.trim())
}

function isBlockStart(line: string): boolean {
  return (
    HEADING_PATTERN.test(line) ||
    UL_PATTERN.test(line) ||
    OL_PATTERN.test(line) ||
    /^\s*```/.test(line) ||
    /^\s*>/.test(line) ||
    HR_PATTERN.test(line) ||
    /^\s*\|.*\|\s*$/.test(line)
  )
}

function parseBlocks(lines: string[]): Block[] {
  const blocks: Block[] = []
  let index = 0

  while (index < lines.length) {
    const line = lines[index]

    if (line.trim() === '') {
      index += 1
      continue
    }

    if (/^\s*```/.test(line)) {
      const code: string[] = []
      index += 1
      while (index < lines.length && !/^\s*```/.test(lines[index])) {
        code.push(lines[index])
        index += 1
      }
      if (index < lines.length) index += 1
      blocks.push({ type: 'code', text: code.join('\n') })
      continue
    }

    const heading = line.match(HEADING_PATTERN)
    if (heading) {
      blocks.push({ type: 'heading', level: heading[1].length, text: heading[2].trim() })
      index += 1
      continue
    }

    if (HR_PATTERN.test(line)) {
      blocks.push({ type: 'hr' })
      index += 1
      continue
    }

    if (/^\s*\|.*\|\s*$/.test(line) && TABLE_SEPARATOR_PATTERN.test(lines[index + 1] ?? '')) {
      const header = splitTableRow(line)
      index += 2
      const rows: string[][] = []
      while (index < lines.length && /^\s*\|.*\|\s*$/.test(lines[index])) {
        rows.push(splitTableRow(lines[index]))
        index += 1
      }
      blocks.push({ type: 'table', header, rows })
      continue
    }

    if (/^\s*>/.test(line)) {
      const quote: string[] = []
      while (index < lines.length && /^\s*>/.test(lines[index])) {
        quote.push(lines[index].replace(/^\s*>\s?/, ''))
        index += 1
      }
      blocks.push({ type: 'quote', text: quote.join('\n') })
      continue
    }

    if (UL_PATTERN.test(line) || OL_PATTERN.test(line)) {
      const ordered = OL_PATTERN.test(line)
      const pattern = ordered ? OL_PATTERN : UL_PATTERN
      const items: string[] = []
      while (index < lines.length) {
        const current = lines[index]
        const match = current.match(pattern)
        if (!match) {
          if (current.trim() === '' || isBlockStart(current)) break
          if (items.length > 0)
            items[items.length - 1] = `${items[items.length - 1]} ${current.trim()}`
          index += 1
          continue
        }
        items.push(match[1].trim())
        index += 1
      }
      blocks.push({ type: 'list', ordered, items })
      continue
    }

    const paragraph: string[] = []
    while (index < lines.length && lines[index].trim() !== '' && !isBlockStart(lines[index])) {
      paragraph.push(lines[index].trim())
      index += 1
    }
    if (paragraph.length === 0) {
      paragraph.push(line.trim())
      index += 1
    }
    blocks.push({ type: 'paragraph', text: paragraph.join('\n') })
  }

  return blocks
}

const HEADING_CLASS: Record<number, string> = {
  1: 'mt-1 mb-3 text-lg font-semibold text-ink',
  2: 'mt-5 mb-2 text-base font-semibold text-ink',
  3: 'mt-4 mb-1.5 text-sm font-semibold text-ink',
  4: 'mt-3 mb-1 text-sm font-medium text-ink-2',
}

interface MarkdownViewProps {
  markdown: string
  className?: string
}

/** 轻量 Markdown 渲染：标题、段落、列表、代码块、引用、表格与行内粗体/代码。 */
export function MarkdownView({ markdown, className }: MarkdownViewProps) {
  const blocks = parseBlocks(markdown.replace(/\r\n/g, '\n').split('\n'))
  return (
    <div className={className}>
      {blocks.map((block, index) => {
        if (block.type === 'heading') {
          const Tag = `h${Math.min(block.level, 4)}` as 'h1' | 'h2' | 'h3' | 'h4'
          return (
            <Tag key={index} className={HEADING_CLASS[block.level]}>
              <InlineText text={block.text} />
            </Tag>
          )
        }
        if (block.type === 'paragraph') {
          return (
            <p key={index} className="my-2 text-sm leading-7 whitespace-pre-line text-ink-2">
              <InlineText text={block.text} />
            </p>
          )
        }
        if (block.type === 'list') {
          const ListTag = block.ordered ? 'ol' : 'ul'
          return (
            <ListTag
              key={index}
              className={`my-2 space-y-1 pl-5 text-sm leading-7 text-ink-2 ${block.ordered ? 'list-decimal' : 'list-disc'}`}
            >
              {block.items.map((item, itemIndex) => (
                <li key={itemIndex}>
                  <InlineText text={item} />
                </li>
              ))}
            </ListTag>
          )
        }
        if (block.type === 'code') {
          return (
            <pre
              key={index}
              className="mono my-3 overflow-x-auto rounded-xl border border-hairline bg-canvas p-3 text-xs leading-6 text-ink-2"
            >
              {block.text}
            </pre>
          )
        }
        if (block.type === 'quote') {
          return (
            <blockquote
              key={index}
              className="my-3 border-l-2 border-brand-line bg-brand-soft/40 py-1.5 pr-3 pl-3 text-sm leading-7 whitespace-pre-line text-ink-2"
            >
              <InlineText text={block.text} />
            </blockquote>
          )
        }
        if (block.type === 'table') {
          return (
            <div key={index} className="my-3 overflow-x-auto rounded-xl border border-hairline">
              <table className="w-full border-collapse text-left text-sm">
                <thead className="bg-canvas text-2xs text-ink-3">
                  <tr>
                    {block.header.map((cell, cellIndex) => (
                      <th
                        key={cellIndex}
                        className="border-b border-hairline px-3 py-2 font-medium"
                      >
                        <InlineText text={cell} />
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {block.rows.map((row, rowIndex) => (
                    <tr key={rowIndex} className="border-b border-hairline last:border-b-0">
                      {block.header.map((_, cellIndex) => (
                        <td key={cellIndex} className="px-3 py-2 align-top text-ink-2">
                          <InlineText text={row[cellIndex] ?? ''} />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
        return <hr key={index} className="my-4 border-hairline" />
      })}
    </div>
  )
}
