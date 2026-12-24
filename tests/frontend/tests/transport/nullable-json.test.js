/** HTTP transport — nullable model replies must not affect authentication. */
import { expect, it, vi } from 'vitest';
import HTTP from '../../core/transport/HTTP.js';

it.each(['get', 'post', 'put'])('%s accepts JSON null', async verb => {
  localStorage.setItem('jwtToken', 'existing');
  fetch.mockResolvedValueOnce({ ok: true, json: async () => null });
  const success = vi.fn();
  const failure = vi.fn();
  const body = verb === 'get' ? [] : [{}];
  HTTP[verb]('/example', ...body, success, failure);
  await vi.waitFor(() => expect(success).toHaveBeenCalledWith(null));
  expect(failure).not.toHaveBeenCalled();
  expect(localStorage.getItem('jwtToken')).toBe('existing');
});

// - 2026-12-16: Check nullable JSON replies with an active session.
