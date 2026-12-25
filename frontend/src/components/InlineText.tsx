const TOKEN_PATTERN = /(\*\*[^*]+\*\*|`[^`]+`)/

interface InlineTextProps {
  text: string
}

/** 仅支持老前端说明文案里的 `**粗体**` 与反引号代码片段。 */
export function InlineText({ text }: InlineTextProps) {
  const parts = text.split(TOKEN_PATTERN).filter((part) => part !== '')
  return (
    <>
      {parts.map((part, index) => {
        if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
          return (
            <strong key={index} className="font-semibold text-ink">
              {part.slice(2, -2)}
            </strong>
          )
        }
        if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
          return (
            <code
              key={index}
              className="mono rounded-[5px] bg-black/[0.055] px-1 py-0.5 text-[0.92em] text-ink-2"
            >
              {part.slice(1, -1)}
            </code>
          )
        }
        return <span key={index}>{part}</span>
      })}
    </>
  )
}
