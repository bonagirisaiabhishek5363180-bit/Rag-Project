import React, { useState, useEffect, useRef } from 'react';
import Navbar from '../components/Navbar';
import Footer from '../components/Footer';
import ProfileAvatar from '../components/ProfileAvatar';
import { AlertTriangleIcon, CheckCircleIcon } from '../components/Icons';
import { useAuth } from '../context/AuthContext';
import { api } from '../api/client';
import { useNavigate } from 'react-router-dom';
import '../styles/auth.css';

export default function ProfilePage() {
  const { user, refreshProfile, logout } = useAuth();
  const navigate = useNavigate();

  const [displayName, setDisplayName] = useState('');
  const [bio, setBio] = useState('');
  const [serverError, setServerError] = useState('');
  const [successMessage, setSuccessMessage] = useState('');
  const [savingText, setSavingText] = useState(false);
  const [deleteConfirmation, setDeleteConfirmation] = useState('');
  const [deletingAccount, setDeletingAccount] = useState(false);

  // Avatar state
  const [previewUrl, setPreviewUrl] = useState(null);
  const [selectedFile, setSelectedFile] = useState(null);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadingAvatar, setUploadingAvatar] = useState(false);
  const [removingAvatar, setRemovingAvatar] = useState(false);

  const fileInputRef = useRef(null);

  // Clear any stale error messages and sync profile details when user loads
  useEffect(() => {
    setServerError('');
    setSuccessMessage('');
  }, []);

  useEffect(() => {
    if (user?.profile) {
      setDisplayName(user.profile.display_name || '');
      setBio(user.profile.bio || '');
      setPreviewUrl(user.profile.avatar_url || null);
    }
  }, [user]);

  const handleTextSubmit = async (e) => {
    e.preventDefault();
    setServerError('');
    setSuccessMessage('');
    setSavingText(true);

    try {
      await api.profile.update({
        display_name: displayName.trim(),
        bio: bio.trim(),
      });
      // Re-fetch to reflect true server/DB state
      await refreshProfile();
      setSuccessMessage('Profile information saved successfully.');
    } catch (err) {
      setServerError(err.message || 'Failed to update profile.');
    } finally {
      setSavingText(false);
    }
  };

  const handleFileChange = (e) => {
    setServerError('');
    setSuccessMessage('');
    const file = e.target.files?.[0];
    if (!file) return;

    // Client-side size check (2 MB)
    if (file.size > 2 * 1024 * 1024) {
      setServerError('Avatar file is too large. Maximum permitted size is 2 MB.');
      if (fileInputRef.current) fileInputRef.current.value = '';
      return;
    }

    // Client-side format check (JPEG, PNG, WebP)
    const validTypes = ['image/jpeg', 'image/png', 'image/webp'];
    if (!validTypes.includes(file.type) && !file.name.match(/\.(jpg|jpeg|png|webp)$/i)) {
      setServerError('Invalid file type. Only JPEG, PNG, and WebP images are allowed.');
      if (fileInputRef.current) fileInputRef.current.value = '';
      return;
    }

    setSelectedFile(file);
    // Local preview URL
    const objectUrl = URL.createObjectURL(file);
    setPreviewUrl(objectUrl);
  };

  const handleUploadAvatar = async () => {
    if (!selectedFile) return;

    setServerError('');
    setSuccessMessage('');
    setUploadingAvatar(true);
    setUploadProgress(10);

    try {
      await api.profile.uploadAvatarWithProgress(selectedFile, (percent) => {
        setUploadProgress(percent);
      });
      // Re-fetch profile to show persisted image from server
      await refreshProfile();
      setSelectedFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      setSuccessMessage('Profile picture uploaded and updated successfully.');
    } catch (err) {
      setServerError(err.message || 'Avatar upload failed.');
      // Revert preview on failure
      setPreviewUrl(user?.profile?.avatar_url || null);
    } finally {
      setUploadingAvatar(false);
      setUploadProgress(0);
    }
  };

  const handleRemoveAvatar = async () => {
    if (!window.confirm('Are you sure you want to remove your profile picture?')) return;

    setServerError('');
    setSuccessMessage('');
    setRemovingAvatar(true);

    try {
      await api.profile.deleteAvatar();
      await refreshProfile();
      setPreviewUrl(null);
      setSelectedFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      setSuccessMessage('Profile picture removed.');
    } catch (err) {
      setServerError(err.message || 'Failed to remove avatar.');
    } finally {
      setRemovingAvatar(false);
    }
  };

  const handleDeleteAccount = async (e) => {
    e.preventDefault();
    if (deleteConfirmation !== 'DELETE') return;

    setServerError('');
    setSuccessMessage('');
    setDeletingAccount(true);

    try {
      await api.profile.deleteAccount({ confirmation: deleteConfirmation });
      await logout();
      navigate('/', { replace: true });
    } catch (err) {
      setServerError(err.message || 'Failed to delete your account and data.');
      setDeletingAccount(false);
    }
  };

  return (
    <>
      <Navbar />
      <main className="auth-container auth-container--profile" id="main-content">
        <div className="auth-card auth-card--wide">
          <div className="auth-header auth-header--left">
            <h1 className="auth-title">Profile Settings</h1>
            <p className="auth-subtitle">
              Manage your identity and avatar stored in Neon PostgreSQL
            </p>
          </div>

          {serverError && (
            <div className="error-banner" role="alert">
              <AlertTriangleIcon size={16} />
              <span>{serverError}</span>
            </div>
          )}

          {successMessage && (
            <div className="success-banner" role="status">
              <CheckCircleIcon size={16} />
              <span>{successMessage}</span>
            </div>
          )}

          {/* Avatar Management Section */}
          <div className="avatar-section">
            <ProfileAvatar
              avatarUrl={previewUrl}
              displayName={displayName || user?.email?.split('@')[0] || 'User'}
              size="profile"
              className="avatar-preview-wrapper"
              imageClassName="avatar-preview-img"
              initialClassName="avatar-placeholder"
            />

            <div className="avatar-controls">
              <span className="avatar-section-title">
                Profile Picture
              </span>
              <span className="avatar-section-help">
                Supports JPEG, PNG, or WebP. Max 2 MB. Re-encoded at 512x512 WebP with stripped EXIF.
              </span>

              <input
                ref={fileInputRef}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                onChange={handleFileChange}
                style={{ display: 'none' }}
                id="avatar-file-input"
              />

              <div className="avatar-btn-row">
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={uploadingAvatar || removingAvatar}
                >
                  {selectedFile ? 'Change selection' : 'Select picture...'}
                </button>

                {selectedFile && (
                  <button
                    type="button"
                    className="btn-submit btn-submit--inline"
                    onClick={handleUploadAvatar}
                    disabled={uploadingAvatar}
                  >
                    {uploadingAvatar ? `Uploading (${uploadProgress}%)...` : 'Upload & Save'}
                  </button>
                )}

                {previewUrl && !selectedFile && (
                  <button
                    type="button"
                    className="btn-danger"
                    onClick={handleRemoveAvatar}
                    disabled={removingAvatar}
                  >
                    {removingAvatar ? 'Removing...' : 'Remove'}
                  </button>
                )}
              </div>

              {uploadingAvatar && (
                <div className="upload-progress-container">
                  <div
                    className="upload-progress-bar"
                    style={{ width: `${uploadProgress}%` }}
                    role="progressbar"
                    aria-valuenow={uploadProgress}
                    aria-valuemin="0"
                    aria-valuemax="100"
                  />
                </div>
              )}
            </div>
          </div>

          {/* Profile Details Form */}
          <form className="auth-form" onSubmit={handleTextSubmit} noValidate>
            <div className="form-group">
              <label className="form-label" htmlFor="profile-email">
                Email address (read-only)
              </label>
              <input
                id="profile-email"
                type="email"
                className="form-input form-input--readonly"
                value={user?.email || ''}
                disabled
              />
            </div>

            <div className="form-group">
              <label className="form-label" htmlFor="profile-display-name">
                Display name
              </label>
              <input
                id="profile-display-name"
                type="text"
                className="form-input"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                maxLength={100}
                placeholder="How you want to be called"
                disabled={savingText}
                required
              />
            </div>

            <div className="form-group">
              <label className="form-label" htmlFor="profile-bio">
                Bio
              </label>
              <textarea
                id="profile-bio"
                className="form-input form-textarea"
                value={bio}
                onChange={(e) => setBio(e.target.value)}
                maxLength={1000}
                placeholder="A short description about yourself..."
                disabled={savingText}
              />
              <span className="profile-char-count">
                {bio.length} / 1000 characters
              </span>
            </div>

            <button type="submit" className="btn-submit" disabled={savingText}>
              {savingText ? 'Saving changes...' : 'Save Profile'}
            </button>
          </form>

          <section className="profile-danger-zone" aria-labelledby="delete-account-heading">
            <h2 id="delete-account-heading">Delete account and data</h2>
            <p>
              This permanently removes your DocSage profile, uploaded documents, indexed data,
              avatar, and login sessions. Conversation history is not stored on the server.
            </p>
            <p>
              Your Google/Neon Auth identity is not deleted. Signing in again with Google may
              create a new DocSage profile.
            </p>
            <form onSubmit={handleDeleteAccount}>
              <label className="form-label" htmlFor="delete-account-confirmation">
                Type DELETE to confirm
              </label>
              <input
                id="delete-account-confirmation"
                className="form-input"
                type="text"
                value={deleteConfirmation}
                onChange={(e) => setDeleteConfirmation(e.target.value)}
                autoComplete="off"
                disabled={deletingAccount}
              />
              <button
                type="submit"
                className="btn-danger"
                disabled={deletingAccount || deleteConfirmation !== 'DELETE'}
              >
                {deletingAccount ? 'Deleting account and data...' : 'Delete my account and data'}
              </button>
            </form>
          </section>
        </div>
      </main>
      <Footer />
    </>
  );
}
