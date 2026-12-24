/** 0 (too weak for the rules) to 4 (very strong); used by the strength meter. */
export function passwordScore(value: string): number {
  if (value.length < 10 || /^\d+$/.test(value)) return 0;
  let score = 1;
  if (value.length >= 14) score += 1;
  if (/[a-z]/.test(value) && /[A-Z]/.test(value)) score += 1;
  if (/\d/.test(value)) score += 1;
  if (/[^A-Za-z0-9]/.test(value)) score += 1;
  return Math.min(score, 4);
}
