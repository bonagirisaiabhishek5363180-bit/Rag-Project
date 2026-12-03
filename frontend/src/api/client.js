const API_BASE_URL = import.meta.env.VITE_API_URL || '';

export class ApiError extends Error {
  constructor(status, code, message, details = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function request(endpoint, options = {}) {
  const url = `${API_BASE_URL}${endpoint}`;
  const config = {
    ...options,
    credentials: 'include',
    headers: {
      'Accept': 'application/json',
      ...options.headers,
    },
  };

  if (config.body && typeof config.body === 'object' && !(config.body instanceof FormData)) {
    config.headers['Content-Type'] = 'application/json';
    config.body = JSON.stringify(config.body);
  }

  let response;
  try {
    response = await fetch(url, config);
  } catch (netErr) {
    throw new ApiError(
      0,
      'NETWORK_ERROR',
      'Unable to connect to the server. Please check your internet connection or verify the server is running.'
    );
  }

  let data = null;
  const contentType = response.headers.get('content-type');
  if (contentType && contentType.includes('application/json')) {
    data = await response.json().catch(() => null);
  } else {
    data = await response.text().catch(() => null);
  }

  if (!response.ok) {
    let code = 'ERROR';
    let message = `Request failed with status ${response.status}`;

    if (data && typeof data === 'object' && data.error) {
      code = data.error.code || code;
      message = data.error.message || message;
    } else if (response.status === 400) {
      code = 'BAD_REQUEST';
      message = 'Invalid request. Please check your input.';
    } else if (response.status === 401) {
      code = 'UNAUTHORIZED';
      message = 'Please log in to continue.';
    } else if (response.status === 403) {
      code = 'FORBIDDEN';
      message = 'You do not have permission to access this resource.';
    } else if (response.status === 404) {
      code = 'NOT_FOUND';
      message = 'The requested resource was not found.';
    } else if (response.status === 409) {
      code = 'CONFLICT';
      message = 'A conflict occurred. This record may already exist.';
    } else if (response.status === 413) {
      code = 'PAYLOAD_TOO_LARGE';
      message = 'File is too large. The maximum permitted size is 2 MB.';
    } else if (response.status === 415) {
      code = 'UNSUPPORTED_MEDIA_TYPE';
      message = 'Unsupported file format. Please upload a valid JPEG, PNG, or WebP image.';
    } else if (response.status === 429) {
      code = 'RATE_LIMIT_EXCEEDED';
      message = 'Too many requests. Please wait a moment before trying again.';
    } else if (response.status >= 500) {
      code = 'SERVER_ERROR';
      message = 'A server error occurred. Please try again shortly.';
    }

    throw new ApiError(response.status, code, message, data?.error?.details);
  }

  return data;
}

export const api = {
  auth: {
    signup: (body) => request('/api/auth/signup', { method: 'POST', body }),
    verifyEmail: (body) => request('/api/auth/verify-email', { method: 'POST', body }),
    resendVerification: (body) => request('/api/auth/resend-verification', { method: 'POST', body }),
    login: (body) => request('/api/auth/login', { method: 'POST', body }),
    oauthSync: (body) => request('/api/auth/oauth-sync', { method: 'POST', body }),
    logout: () => request('/api/auth/logout', { method: 'POST' }),
    getMe: () => request('/api/me', { method: 'GET' }),
    forgotPassword: (body) => request('/api/auth/forgot-password', { method: 'POST', body }),
    resetPassword: (body) => request('/api/auth/reset-password', { method: 'POST', body }),
  },
  profile: {
    get: () => request('/api/profile', { method: 'GET' }),
    update: (body) => request('/api/profile', { method: 'PATCH', body }),
    deleteAccount: (body) => request('/api/profile', { method: 'DELETE', body }),
    deleteAvatar: () => request('/api/profile/avatar', { method: 'DELETE' }),
    uploadAvatarWithProgress: (file, onProgress) => {
      return new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        const url = `${API_BASE_URL}/api/profile/avatar`;

        xhr.open('PUT', url, true);
        xhr.withCredentials = true;

        if (xhr.upload && onProgress) {
          xhr.upload.onprogress = (event) => {
            if (event.lengthComputable) {
              const percent = Math.round((event.loaded / event.total) * 100);
              onProgress(percent);
            }
          };
        }

        xhr.onload = () => {
          let responseData = null;
          try {
            responseData = JSON.parse(xhr.responseText);
          } catch (e) {
            responseData = xhr.responseText;
          }

          if (xhr.status >= 200 && xhr.status < 300) {
            resolve(responseData);
          } else {
            let code = 'UPLOAD_ERROR';
            let message = 'Upload failed';
            if (responseData && responseData.error) {
              code = responseData.error.code;
              message = responseData.error.message;
            } else if (xhr.status === 413) {
              code = 'PAYLOAD_TOO_LARGE';
              message = 'Avatar file exceeds the maximum allowed size of 2 MB.';
            } else if (xhr.status === 415) {
              code = 'UNSUPPORTED_MEDIA_TYPE';
              message = 'Invalid file type. Only JPEG, PNG, and WebP images are allowed.';
            }
            reject(new ApiError(xhr.status, code, message));
          }
        };

        xhr.onerror = () => {
          reject(new ApiError(0, 'NETWORK_ERROR', 'Network error during avatar upload.'));
        };

        const formData = new FormData();
        formData.append('avatar', file);
        xhr.send(formData);
      });
    },
  },
};
