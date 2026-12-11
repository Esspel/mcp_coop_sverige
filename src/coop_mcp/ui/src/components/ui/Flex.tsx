import { ReactNode, CSSProperties } from 'react';

export interface FlexProps {
  children: ReactNode;
  direction?: 'row' | 'column' | 'row-reverse' | 'column-reverse';
  gap?: string | number;
  className?: string;
  style?: CSSProperties;
  wrap?: 'wrap' | 'nowrap' | 'wrap-reverse';
  align?: 'stretch' | 'center' | 'flex-start' | 'flex-end' | 'baseline';
  justify?: 'flex-start' | 'center' | 'flex-end' | 'space-between' | 'space-around' | 'space-evenly';
  items?: 'stretch' | 'center' | 'flex-start' | 'flex-end' | 'baseline';
}

export function Flex({
  children,
  direction = 'row',
  gap = 0,
  className = '',
  style,
  wrap,
  align,
  justify,
  items,
}: FlexProps) {
  // Callers pass unitless strings ("2", "3") as Tailwind-scale numbers; a bare
  // number is invalid CSS, so map 2->8px, 3->12px (CDS xsm/sm). Literal px: the
  // --cds-spacing-* tokens only exist under html.theme-id26-*, so a var() here
  // resolves to nothing (gap: normal) whenever the host theme hasn't landed.
  const gapMap: Record<string, string> = { '2': '8px', '3': '12px' };
  const baseStyle: CSSProperties = {
    display: 'flex',
    flexDirection: direction,
    gap: typeof gap === 'number' ? (gapMap[String(gap)] ?? `${gap}px`) : (gapMap[gap] ?? gap),
    flexWrap: wrap,
    alignItems: align || items,
    justifyContent: justify,
  };

  return <div style={{ ...baseStyle, ...style }} className={className}>{children}</div>;
}