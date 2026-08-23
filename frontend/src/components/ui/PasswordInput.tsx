import { useId, useState } from 'react';
import { Eye, EyeOff } from 'lucide-react';
import { cn } from '../../lib/cn';

/**
 * A password field with a show/hide toggle.
 *
 * Masking is the default, and the toggle never persists across fields or
 * renders — a revealed password should not survive navigating away and back.
 *
 * The button is `type="button"` on purpose: inside a form, the default
 * `submit` would fire the form every time someone peeked at their password.
 */
export function PasswordInput({
  value,
  onChange,
  className,
  autoComplete = 'current-password',
  id,
  ...rest
}: {
  value: string;
  onChange: (next: string) => void;
  className?: string;
  autoComplete?: string;
  id?: string;
} & Omit<
  React.InputHTMLAttributes<HTMLInputElement>,
  'value' | 'onChange' | 'type' | 'className' | 'id'
>) {
  const [visible, setVisible] = useState(false);
  const generatedId = useId();
  const inputId = id ?? generatedId;

  return (
    <span className="relative block">
      <input
        id={inputId}
        type={visible ? 'text' : 'password'}
        value={value}
        onChange={(event) => {
          onChange(event.target.value);
        }}
        autoComplete={autoComplete}
        // Room on the right so long passwords never run under the button.
        className={cn(className, 'pr-11')}
        {...rest}
      />
      <button
        type="button"
        onClick={() => {
          setVisible((shown) => !shown);
        }}
        // The state is conveyed by the label, not by the icon alone — a screen
        // reader gets "Show password" / "Hide password".
        aria-label={visible ? 'Hide password' : 'Show password'}
        aria-controls={inputId}
        aria-pressed={visible}
        className="absolute inset-y-0 right-0 flex items-center rounded-r-lg px-3 text-slate-500 transition hover:text-brand-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-900"
      >
        {visible ? (
          <EyeOff aria-hidden className="size-5" />
        ) : (
          <Eye aria-hidden className="size-5" />
        )}
      </button>
    </span>
  );
}
