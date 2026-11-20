import { z } from "zod";

export const MAX_MESSAGE_LENGTH = 8000;

export const messageSchema = z
  .string()
  .transform((v) => v.trim())
  .pipe(z.string().min(1, "Message must not be empty").max(MAX_MESSAGE_LENGTH, `Message must be at most ${MAX_MESSAGE_LENGTH} characters`));

export function validateMessage(raw: string): { ok: true; value: string } | { ok: false; error: string } {
  const parsed = messageSchema.safeParse(raw);
  return parsed.success ? { ok: true, value: parsed.data } : { ok: false, error: parsed.error.issues[0].message };
}

export const profileSchema = z.object({
  full_name: z.string().trim().min(2, "Full name must be at least 2 characters").max(100, "Full name is too long"),
});
export type ProfileValues = z.infer<typeof profileSchema>;

export const renameSchema = z.object({
  title: z.string().trim().min(1, "Title must not be blank").max(200, "Title is too long"),
});
