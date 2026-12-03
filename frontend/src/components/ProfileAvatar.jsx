import React, { useState } from 'react';

export default function ProfileAvatar({
  avatarUrl,
  displayName,
  size = 'navbar',
  className = '',
  imageClassName = '',
  initialClassName = '',
}) {
  const [imageState, setImageState] = useState({ url: null, status: 'idle' });
  const name = typeof displayName === 'string' ? displayName.trim() : '';
  const initial = Array.from(name)[0]?.toLocaleUpperCase() || 'U';
  const imageStatus = imageState.url === avatarUrl ? imageState.status : 'loading';
  const shouldRenderImage = Boolean(avatarUrl) && imageStatus !== 'error';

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
          src={avatarUrl}
          alt=""
          onLoad={() => setImageState({ url: avatarUrl, status: 'loaded' })}
          onError={() => setImageState({ url: avatarUrl, status: 'error' })}
        />
      )}
    </span>
  );
}
