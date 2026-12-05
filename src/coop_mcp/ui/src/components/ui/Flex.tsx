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
  const baseStyle: CSSProperties = {
    display: 'flex',
    flexDirection: direction,
    gap: typeof gap === 'number' ? `${gap}px` : gap,
    flexWrap: wrap,
    alignItems: align || items,
    justifyContent: justify,
  };

  return <div style={{ ...baseStyle, ...style }} className={className}>{children}</div>;
}