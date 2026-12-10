export class ApiError extends Error {
  constructor(statusCode) {
    super('The request could not be completed.');
    this.name = 'ApiError';
    this.statusCode = statusCode;
  }
}

export async function apiRequest(path, { baseUrl = '', sessionId, ...options } = {}) {
  const headers = new Headers(options.headers);
  if (sessionId) {
    headers.set('X-Session-ID', sessionId);
  }

  const response = await fetch(`${baseUrl}${path}`, {
    ...options,
    headers,
  });
  const responseText = response.status === 204 ? '' : await response.text();
  let payload = null;

  if (responseText) {
    try {
      payload = JSON.parse(responseText);
    } catch {
      throw new Error('The service returned an unexpected response. Please try again.');
    }
  }

  if (!response.ok) {
    // Keep internal server details out of user-facing messages.
    throw new ApiError(response.status);
  }

  return payload;
}

export function getErrorMessage(error) {
  if (error instanceof ApiError) {
    switch (error.statusCode) {
      case 401:
        return 'Your session has expired. Refresh the page to continue.';
      case 404:
        return 'The requested document or content could not be found.';
      case 413:
        return 'The file or request is too large. Reduce its size and try again.';
      case 415:
        return 'This file type or format is not supported.';
      case 422:
        return 'We could not process this request. Check the file or input and try again.';
      case 502:
      case 503:
        return 'The document service is temporarily unavailable. Please try again later.';
      default:
        return 'Something went wrong while processing your request. Please try again.';
    }
  }
  return 'Something went wrong while processing your request. Please try again.';
}
