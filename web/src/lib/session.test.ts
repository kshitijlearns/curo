import { describe, expect, it } from 'vitest';

import { emailRedirect, isEmailUser, sendCodeError } from '@/lib/session';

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

describe('sendCodeError', () => {
  it('explains a mail limit in plain words', () => {
    expect(sendCodeError('email rate limit exceeded')).toMatch(/Wait about an hour/);
  });
  it('keeps any other message as it is', () => {
    expect(sendCodeError('Invalid email')).toBe('Invalid email');
  });
});

describe('isEmailUser', () => {
  it('counts a saved account with an email', () => {
    expect(isEmailUser({ email: 'a@example.com', is_anonymous: false })).toBe(true);
  });
  it('does not count a guest or no session', () => {
    expect(isEmailUser({ email: '', is_anonymous: true })).toBe(false);
    expect(isEmailUser(null)).toBe(false);
  });
});
