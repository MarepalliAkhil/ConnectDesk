import { z } from 'zod';

/** Quick checks before a form is sent. The server repeats every one and has the final say. */
export type Errors = Record<string, string>;

export const password = z
  .string()
  .min(10, 'Use at least 10 characters.')
  .refine((v) => !/^\d+$/.test(v), 'Use more than only numbers.');
const email = z.string().trim().pipe(z.email('Enter a valid email address.'));
const name = z.string().trim().min(2, 'Enter your name.');

export const loginSchema = z.object({ email, password: z.string().min(1, 'Enter your password.') });
export const registerSchema = z.object({
  full_name: name,
  organisation: z.string().trim().min(2, 'Enter the name of your organisation.'),
  email,
  password,
  accept_terms: z.boolean().refine(Boolean, 'Accept the Terms and the Privacy Policy to create an account.'),
});
export const forgotSchema = z.object({ email });
export const resetSchema = z
  .object({ password, confirm: z.string() })
  .refine((v) => v.password === v.confirm, { path: ['confirm'], message: 'The two passwords do not match.' });
export const noteSchema = z.object({ title: z.string().trim().min(1, 'Give the note a title.').max(160, 'Use at most 160 characters.') });

export function validate<T>(schema: z.ZodType<T>, values: unknown): { data: T | null; errors: Errors } {
  const result = schema.safeParse(values);
  if (result.success) return { data: result.data, errors: {} };
  const errors: Errors = {};
  for (const issue of result.error.issues) errors[issue.path.join('.')] ??= issue.message;
  return { data: null, errors };
}
