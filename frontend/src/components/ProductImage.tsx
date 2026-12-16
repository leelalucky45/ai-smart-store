"use client";

import { useState } from "react";

type Props = { src: string | null; alt: string; className?: string };

export default function ProductImage({ src, alt, className = "" }: Props) {
  const [failed, setFailed] = useState(false);

  if (!src || failed) {
    return (
      <div
        className={`flex items-center justify-center bg-slate-100 text-sm text-slate-500 ${className}`}
      >
        No image
      </div>
    );
  }

  return (
    // A plain <img>, because admins can use an image from any website and
    // next/image only accepts sites listed in next.config.ts.
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={src}
      alt={alt}
      loading="lazy"
      className={`object-contain ${className}`}
      onError={() => setFailed(true)}
      // Catches an image that failed before React had loaded.
      ref={(image) => {
        if (image?.complete && image.naturalWidth === 0) setFailed(true);
      }}
    />
  );
}
