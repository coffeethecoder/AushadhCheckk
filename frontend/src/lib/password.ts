/**
 * Password strength feedback for the register form (P2).
 *
 * CLAUDE.md §3.1 is deliberate about this: minimum length 12, checked against a
 * common-password list, and **no arbitrary complexity rules**. So this scores
 * strength to guide the user, but the only thing that BLOCKS submission is
 * length and the common list. We never demand a symbol or a digit — those rules
 * push people toward `Password1!` and are worse than useless.
 *
 * This is UX. The server enforces all of it again, against a much larger list.
 */

export const MIN_PASSWORD_LENGTH = 12;

/**
 * A small slice of the most-used passwords, plus terms specific to this product
 * that users would predictably reach for. The server checks against a full list
 * (e.g. HaveIBeenPwned's k-anonymity API or a local top-100k); this only catches
 * the worst offenders before a round trip.
 */
const COMMON = new Set([
  '123456789012',
  'password1234',
  'qwertyuiop12',
  'administrator',
  'passwordpassword',
  'aushadhcheck',
  'aushadhcheck1',
  'medicine1234',
  'pharmacy1234',
  'letmein12345',
  'welcome12345',
  'iloveyou1234',
  'abc123456789',
  'qwerty123456',
  '111111111111',
  '000000000000',
]);

export type Strength = 'weak' | 'fair' | 'good' | 'strong';

export interface PasswordAssessment {
  strength: Strength;
  /** 0–4, for the meter. */
  score: number;
  /** True when the password may be submitted. Length and common-list only. */
  acceptable: boolean;
  /** Why it was rejected, if it was. */
  problem: 'too_short' | 'too_common' | null;
}

function isSequential(value: string): boolean {
  let runs = 0;
  for (let i = 2; i < value.length; i += 1) {
    const a = value.charCodeAt(i - 2);
    const b = value.charCodeAt(i - 1);
    const c = value.charCodeAt(i);
    if (b === a + 1 && c === b + 1) runs += 1;
  }
  return runs >= 3;
}

export function assessPassword(value: string): PasswordAssessment {
  const normalised = value.toLowerCase();

  if (value.length < MIN_PASSWORD_LENGTH) {
    return {
      strength: 'weak',
      score: value.length === 0 ? 0 : 1,
      acceptable: false,
      problem: 'too_short',
    };
  }
  if (COMMON.has(normalised)) {
    return { strength: 'weak', score: 1, acceptable: false, problem: 'too_common' };
  }

  // Length dominates, as it should. Variety is a mild bonus, never a rule.
  let score = 2;
  if (value.length >= 16) score += 1;
  if (value.length >= 20) score += 1;

  const classes = [/[a-z]/, /[A-Z]/, /[0-9]/, /[^A-Za-z0-9]/].filter((re) => re.test(value)).length;
  if (classes >= 3 && value.length >= 14) score += 1;

  // Obvious patterns pull it back down.
  if (/^(.)\1+$/.test(value) || isSequential(normalised)) score = 2;

  score = Math.min(4, score);
  const strength: Strength =
    score >= 4 ? 'strong' : score === 3 ? 'good' : score === 2 ? 'fair' : 'weak';

  return { strength, score, acceptable: true, problem: null };
}
