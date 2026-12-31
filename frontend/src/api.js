const API_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';
const ACCESS_KEY = 'flowpilot.access';
const REFRESH_KEY = 'flowpilot.refresh';

export const getAccessToken = () => localStorage.getItem(ACCESS_KEY);
export const clearSession = () => {
  localStorage.removeItem(ACCESS_KEY);
  localStorage.removeItem(REFRESH_KEY);
};

export const request = async (path, options = {}) => {
  const headers = new Headers(options.headers || {});
  const token = getAccessToken();
  if (token) headers.set('Authorization', `Bearer ${token}`);
  if (options.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
  let response;
  try {
    response = await fetch(`${API_URL}${path}`, { ...options, headers });
  } catch {
    throw new Error(`Cannot reach FlowPilot API at ${API_URL}. Start the backend and try again.`);
  }
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      message = body.detail || message;
    } catch {
      message = `Request failed (${response.status})`;
    }
    throw new Error(message);
  }
  if (response.status === 204) return null;
  return response.json();
};

export const signIn = async (path, payload) => {
  const response = await request(path, { method: 'POST', body: JSON.stringify(payload) });
  localStorage.setItem(ACCESS_KEY, response.access_token);
  localStorage.setItem(REFRESH_KEY, response.refresh_token);
  return response.user;
};

export const signOut = () => clearSession();

export const downloadFile = async (path, fallbackFilename) => {
  const headers = new Headers();
  const token = getAccessToken();
  if (token) headers.set('Authorization', `Bearer ${token}`);
  let response;
  try {
    response = await fetch(`${API_URL}${path}`, { headers });
  } catch {
    throw new Error(`Cannot reach FlowPilot API at ${API_URL}. Start the backend and try again.`);
  }
  if (!response.ok) {
    let message = `Download failed (${response.status})`;
    try {
      const body = await response.json();
      message = body.detail || message;
    } catch {
      message = `Download failed (${response.status})`;
    }
    throw new Error(message);
  }
  const blob = await response.blob();
  const disposition = response.headers.get('Content-Disposition') || '';
  const match = disposition.match(/filename="?([^";]+)"?/i);
  const filename = match?.[1] || fallbackFilename;
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  link.click();
  URL.revokeObjectURL(link.href);
};
