import React, { useState } from 'react';
import { apiUrl } from '../api/config';

export default function ProfileAvatar({
  avatarUrl,
  displayName,
  size = 'navbar',
  className = '',
  imageClassName = '',
  initialClassName = '',
}) {
  const [imageState, setImageState] = useState({ url: null, status: 'idle' });
  const resolvedAvatarUrl = apiUrl(avatarUrl);
  const name = typeof displayName === 'string' ? displayName.trim() : '';
  const initial = Array.from(name)[0]?.toLocaleUpperCase() || 'U';
  const imageStatus = imageState.url === resolvedAvatarUrl ? imageState.status : 'loading';
  const shouldRenderImage = Boolean(resolvedAvatarUrl) && imageStatus !== 'error';

  return (
    <span
      className={`profile-avatar profile-avatar--${size} ${className}`.trim()}
      aria-hidden="true"
    >
      <span className={`profile-avatar__initial ${initialClassName}`.trim()}>
        {initial}
      </span>
      {shouldRenderImage && (
        <img
          className={`profile-avatar__image ${imageClassName} ${
            imageStatus === 'loaded' ? 'profile-avatar__image--ready' : ''
          }`.trim()}
          src={resolvedAvatarUrl}
          alt=""
          referrerPolicy="no-referrer"
          onLoad={() => setImageState({ url: resolvedAvatarUrl, status: 'loaded' })}
          onError={() => setImageState({ url: resolvedAvatarUrl, status: 'error' })}
        />
      )}
    </span>
  );
}
