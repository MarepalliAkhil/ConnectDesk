/** People never see or reach this field; automated senders fill it in, and the server drops their message. */
export function HiddenField({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <div hidden>
      <label>
        Website
        <input tabIndex={-1} autoComplete="off" value={value} onChange={(e) => onChange(e.target.value)} />
      </label>
    </div>
  );
}
