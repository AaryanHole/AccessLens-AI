interface AccessibleToggleProps {
  checked: boolean;
  disabled?: boolean;
  onChange: (checked: boolean) => void;
}

/**
 * Switch between the broken fixture and its accessible variant. When the variant
 * exists it is a second served document, so scanning it produces its own result.
 */
export function AccessibleToggle({ checked, disabled = false, onChange }: AccessibleToggleProps) {
  return (
    <label
      className={
        "inline-flex cursor-pointer items-center gap-2 text-xs text-mist-400 " +
        (disabled ? "cursor-not-allowed opacity-50" : "")
      }
    >
      <input
        type="checkbox"
        role="switch"
        checked={checked}
        disabled={disabled}
        onChange={(event) => onChange(event.target.checked)}
        className="al-focus h-4 w-4 rounded border-white/20 bg-ink-900 accent-accent-400"
      />
      Show the accessible variant
    </label>
  );
}
