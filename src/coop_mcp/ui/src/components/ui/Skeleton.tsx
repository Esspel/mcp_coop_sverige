export interface SkeletonProps {
  className?: string;
  style?: React.CSSProperties;
}

export function Skeleton({ className = '', style = {} }: SkeletonProps) {
  return (
    <div
      className={`animate-pulse rounded bg-[var(--color-bg-tertiary)] ${className}`}
      style={{
        background: 'linear-gradient(90deg, var(--color-bg-tertiary) 25%, var(--color-bg-hover, var(--color-border-light)) 50%, var(--color-bg-tertiary) 75%)',
        backgroundSize: '200% 100%',
        animation: 'shimmer 1.5s infinite',
        ...style,
      }}
    />
  );
}

export interface SkeletonTextProps {
  lines?: number;
  className?: string;
}

export function SkeletonText({ lines = 3, className = '' }: SkeletonTextProps) {
  return (
    <div className={className}>
      {Array.from({ length: lines }).map((_, i) => (
        <Skeleton key={i} style={{ height: '1rem', width: i === lines - 1 ? '60%' : '100%', marginBottom: '0.5rem' }} />
      ))}
    </div>
  );
}