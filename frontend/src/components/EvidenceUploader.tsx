"use client";

import { useEffect, useId, useRef, useState } from "react";
import { ApiError, deleteEvidence, uploadEvidence } from "@/lib/api";
import type { Evidence } from "@/lib/types";

type Uploading = { key: string; name: string; preview: string; progress: number };

type Props = {
  orderItemId: string;
  photos: Evidence[];
  onChange: (update: (photos: Evidence[]) => Evidence[]) => void;
  maxImages: number;
  maxMb: number;
  types: string[];
  /** At least this many photos are needed for the chosen reason. */
  required: number;
};

/**
 * Photo evidence for a return. Each photo is uploaded as soon as it is chosen, to
 * the store's private storage; the backend checks the real file type and size again.
 */
export default function EvidenceUploader({ orderItemId, photos, onChange, maxImages, maxMb, types, required }: Props) {
  const inputId = useId();
  const input = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState<Uploading[]>([]);
  const [message, setMessage] = useState("");
  // Local previews of photos picked on this page, so they show without a download.
  const [previews, setPreviews] = useState<Record<string, string>>({});
  const created = useRef<string[]>([]);

  // Free the local previews when leaving the page.
  useEffect(() => () => created.current.forEach((url) => URL.revokeObjectURL(url)), []);

  const spaceLeft = maxImages - photos.length - uploading.length;

  async function upload(file: File) {
    const key = crypto.randomUUID();
    const preview = URL.createObjectURL(file);
    created.current.push(preview);
    setUploading((list) => [...list, { key, name: file.name, preview, progress: 0 }]);
    try {
      const photo = await uploadEvidence(orderItemId, file, (progress) =>
        setUploading((list) => list.map((u) => (u.key === key ? { ...u, progress } : u))),
      );
      setPreviews((map) => ({ ...map, [photo.id]: preview }));
      onChange((list) => [...list, photo]);
    } catch (error) {
      setMessage(
        `${file.name}: ${error instanceof ApiError && error.detail ? error.detail : "The upload failed. Please try again."}`,
      );
    } finally {
      setUploading((list) => list.filter((u) => u.key !== key));
    }
  }

  function handleFiles(files: FileList | null) {
    setMessage("");
    if (!files) return;
    const chosen = Array.from(files);
    const problems: string[] = [];
    const accepted = chosen.filter((file) => {
      if (!types.includes(file.type)) problems.push(`${file.name} isn't a JPEG, PNG or WebP image.`);
      else if (file.size > maxMb * 1024 * 1024) problems.push(`${file.name} is larger than ${maxMb} MB.`);
      else return true;
      return false;
    });
    if (accepted.length > spaceLeft) {
      problems.push(`You can add ${spaceLeft} more ${spaceLeft === 1 ? "photo" : "photos"}.`);
    }
    setMessage(problems.join(" "));
    accepted.slice(0, Math.max(spaceLeft, 0)).forEach((file) => void upload(file));
    if (input.current) input.current.value = ""; // Lets the same file be chosen again.
  }

  async function remove(photo: Evidence) {
    setMessage("");
    try {
      await deleteEvidence(photo.id);
    } catch (error) {
      // 404: it's already gone, which is what we wanted.
      if (!(error instanceof ApiError && error.status === 404)) {
        setMessage("We couldn't remove that photo. Please try again.");
        return;
      }
    }
    onChange((list) => list.filter((p) => p.id !== photo.id));
  }

  return (
    <fieldset className="space-y-3">
      <legend className="font-medium">
        Photos {required > 0 ? <span className="text-red-700">(at least {required} required)</span> : "(optional)"}
      </legend>
      <p className="text-sm text-slate-600">
        Show the problem clearly. Up to {maxImages} JPEG, PNG or WebP images, {maxMb} MB each. Photos are
        stored privately and only our support team can see them.
      </p>

      {(photos.length > 0 || uploading.length > 0) && (
        <ul className="flex flex-wrap gap-3">
          {photos.map((photo, index) => (
            <li key={photo.id} className="w-28 space-y-1">
              <PhotoThumb src={previews[photo.id] ?? photo.url} alt={`Photo ${index + 1}`} />
              <button
                type="button"
                onClick={() => void remove(photo)}
                className="w-full rounded-md border border-slate-300 px-2 py-1 text-xs font-medium hover:bg-slate-100"
              >
                Remove<span className="sr-only"> photo {index + 1}</span>
              </button>
            </li>
          ))}
          {uploading.map((u) => (
            <li key={u.key} className="w-28 space-y-1">
              <PhotoThumb src={u.preview} alt={`Uploading ${u.name}`} faded />
              <progress
                value={u.progress}
                max={1}
                className="h-2 w-full"
                aria-label={`Uploading ${u.name}`}
              />
            </li>
          ))}
        </ul>
      )}

      {spaceLeft > 0 && (
        <div>
          <input
            ref={input}
            id={inputId}
            type="file"
            accept={types.join(",")}
            multiple
            className="peer sr-only"
            onChange={(event) => handleFiles(event.target.files)}
          />
          <label
            htmlFor={inputId}
            className="inline-block cursor-pointer rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium hover:bg-slate-100 peer-focus-visible:ring-2 peer-focus-visible:ring-slate-500"
          >
            {photos.length > 0 ? "Add another photo" : "Add photos"}
          </label>
        </div>
      )}
      <p role="status" aria-live="polite" className="text-sm text-red-700">
        {message}
      </p>
    </fieldset>
  );
}

function PhotoThumb({ src, alt, faded = false }: { src: string | null; alt: string; faded?: boolean }) {
  if (!src) {
    return (
      <div className="flex h-28 w-28 items-center justify-center rounded-md bg-slate-100 text-xs text-slate-500">
        Preview unavailable
      </div>
    );
  }
  return (
    // A signed link or a local preview: next/image can't optimise either.
    // eslint-disable-next-line @next/next/no-img-element
    <img src={src} alt={alt} className={`h-28 w-28 rounded-md object-cover ${faded ? "opacity-60" : ""}`} />
  );
}
