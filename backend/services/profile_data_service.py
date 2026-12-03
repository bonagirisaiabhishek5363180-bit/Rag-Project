import logging
import os
import shutil
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as DBSession

from backend.core.errors import AppError
from backend.models.profile import Profile
from backend.models.rag import RagChunk, RagDocument
from backend.models.user import EmailVerificationCode, PasswordResetToken, Session, User
from backend.services.storage_service import StorageDeletionError, delete_objects_by_prefix
from retrieval.vector_search import delete_profile_store, profile_storage_key

logger = logging.getLogger("docsage.profile_data")
DEFAULT_PROFILE_SOURCES_ROOT = Path(__file__).resolve().parents[2] / "sources" / "profiles"
PROFILE_SOURCES_ROOT = DEFAULT_PROFILE_SOURCES_ROOT


def _sources_root() -> Path:
    if PROFILE_SOURCES_ROOT != DEFAULT_PROFILE_SOURCES_ROOT:
        return PROFILE_SOURCES_ROOT
    env_dir = os.getenv("SOURCES_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve() / "profiles"
    return PROFILE_SOURCES_ROOT


def profile_sources_dir(user_id: str) -> Path:
    return _sources_root() / profile_storage_key(user_id)


def _remove_profile_sources(user_id: str):
    root = _sources_root().resolve()
    path = profile_sources_dir(user_id).resolve()
    if path.parent != root:
        raise ValueError("Profile source path is outside its expected directory.")
    if path.exists():
        shutil.rmtree(path)


def delete_profile_account(db: DBSession, user: User):
    owner_key = profile_storage_key(user.id)

    try:
        document_ids = [
            row[0]
            for row in db.query(RagDocument.id).filter(RagDocument.owner_id == user.id).all()
        ]
        db.query(EmailVerificationCode.id).filter(EmailVerificationCode.user_id == user.id).all()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Could not prepare account-data deletion.")
        raise AppError(
            code="ACCOUNT_DELETE_FAILED",
            message="Could not prepare account deletion. Please try again later.",
            status_code=503,
        ) from exc

    try:
        delete_objects_by_prefix(f"documents/{owner_key}/")
        delete_objects_by_prefix(f"avatars/{user.id}/")
        delete_profile_store(user.id)
        _remove_profile_sources(user.id)
    except (StorageDeletionError, OSError, ValueError) as exc:
        logger.exception("Could not remove all stored profile data.")
        raise AppError(
            code="ACCOUNT_DATA_DELETE_FAILED",
            message="Some stored data could not be deleted. Your account is still active; please try again.",
            status_code=503,
        ) from exc

    try:
        if document_ids:
            db.query(RagChunk).filter(RagChunk.document_id.in_(document_ids)).delete(
                synchronize_session=False
            )
        db.query(RagDocument).filter(RagDocument.owner_id == user.id).delete(
            synchronize_session=False
        )
        db.query(EmailVerificationCode).filter(
            EmailVerificationCode.user_id == user.id
        ).delete(synchronize_session=False)
        db.query(PasswordResetToken).filter(
            PasswordResetToken.user_id == user.id
        ).delete(synchronize_session=False)
        db.query(Session).filter(Session.user_id == user.id).delete(synchronize_session=False)
        db.query(Profile).filter(Profile.user_id == user.id).delete(synchronize_session=False)
        db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Could not finish account-data deletion.")
        raise AppError(
            code="ACCOUNT_DELETE_FAILED",
            message="Could not finish account deletion. Please try again.",
            status_code=503,
        ) from exc
