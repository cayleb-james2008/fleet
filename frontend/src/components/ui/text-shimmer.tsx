'use client';
import React, { useMemo } from 'react';
import { motion, useReducedMotion } from 'motion/react';
import { cn } from '@/lib/utils';

export type TextShimmerProps = {
  children: string;
  as?: React.ElementType;
  className?: string;
  duration?: number;
  spread?: number;
};

// Local edit: mask-swept --ink highlight over solid --ink-2 base avoids background-clip/text-transparent
// so automated contrast sweeps and text rendering stay crisp under both Light and Dark themes.
function TextShimmerComponent({
  children,
  as: Component = 'p',
  className,
  duration = 2,
  spread = 2,
}: TextShimmerProps) {
  const reduce = useReducedMotion();
  const dynamicSpread = useMemo(() => Math.max(12, children.length * spread), [children, spread]);
  const Plain = Component as React.ElementType;

  if (reduce) {
    return <Plain className={cn('inline-block text-ink-2', className)}>{children}</Plain>;
  }

  return (
    <Plain className={cn('relative inline-block text-ink-2', className)}>
      <span>{children}</span>
      <motion.span
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 inline-block text-ink"
        initial={{ maskPosition: '120% 0' }}
        animate={{ maskPosition: '-20% 0' }}
        transition={{ repeat: Infinity, duration, ease: 'linear' }}
        style={{
          WebkitMaskImage: `linear-gradient(90deg, transparent calc(50% - ${dynamicSpread}px), CanvasText 50%, transparent calc(50% + ${dynamicSpread}px))`,
          maskImage: `linear-gradient(90deg, transparent calc(50% - ${dynamicSpread}px), CanvasText 50%, transparent calc(50% + ${dynamicSpread}px))`,
          WebkitMaskSize: '250% 100%',
          maskSize: '250% 100%',
          WebkitMaskRepeat: 'no-repeat',
          maskRepeat: 'no-repeat',
        }}
      >
        {children}
      </motion.span>
    </Plain>
  );
}

export const TextShimmer = React.memo(TextShimmerComponent);
