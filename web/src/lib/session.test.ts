import { describe, expect, it } from 'vitest';

import { emailRedirect } from '@/lib/session';

describe('emailRedirect', () => {
  it('sends sign-in mail links back to the site the person is on', () => {
    expect(emailRedirect('https://curo-git-agentic-web.vercel.app')).toBe('https://curo-git-agentic-web.vercel.app/');
    expect(emailRedirect('http://localhost:3000/')).toBe('http://localhost:3000/');
  });
  it('leaves the choice to Supabase when there is no web origin', () => {
    expect(emailRedirect(undefined)).toBeUndefined();
    expect(emailRedirect('null')).toBeUndefined();
  });
});
