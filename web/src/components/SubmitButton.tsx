/** زر إرسال بعرض كامل يعرض `label`، أو «لحظة…» ويكون معطَّلاً ما دامت `busy`. */
export default function SubmitButton({ busy, label }: { busy: boolean; label: string }) {
  return (
    <button
      type="submit"
      disabled={busy}
      className="w-full rounded-xl bg-teal-700 px-4 py-2.5 font-semibold text-white hover:bg-teal-800 disabled:cursor-not-allowed disabled:opacity-60"
    >
      {busy ? "لحظة…" : label}
    </button>
  );
}
