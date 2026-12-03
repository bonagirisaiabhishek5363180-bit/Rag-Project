import React from 'react';
import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import ProfileAvatar from '../components/ProfileAvatar';

describe('ProfileAvatar', () => {
  it('shows the first letter when there is no profile photo', () => {
    const { container } = render(<ProfileAvatar displayName="Sonia Patel" />);

    expect(screen.getByText('S')).toBeInTheDocument();
    expect(container.querySelector('img')).not.toBeInTheDocument();
  });

  it('keeps the initial visible when a profile photo fails to load', () => {
    const { container } = render(
      <ProfileAvatar avatarUrl="https://images.example.com/avatar.webp" displayName="Adithya" />
    );
    const image = container.querySelector('img');

    expect(screen.getByText('A')).toBeInTheDocument();
    fireEvent.error(image);

    expect(screen.getByText('A')).toBeInTheDocument();
    expect(container.querySelector('img')).not.toBeInTheDocument();
  });

  it('shows a valid photo after it loads', () => {
    const { container } = render(
      <ProfileAvatar avatarUrl="https://images.example.com/avatar.webp" displayName="Adithya" />
    );
    const image = container.querySelector('img');

    fireEvent.load(image);

    expect(image).toHaveClass('profile-avatar__image--ready');
  });
});
