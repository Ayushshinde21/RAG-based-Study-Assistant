from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv

load_dotenv(PROJECT_ROOT / ".env")


def reindex_lecture(lecture: dict, *, dry_run: bool = False, force: bool = False) -> bool:
    from core.vector_store import (
        DEFAULT_EMBEDDING_MODEL,
        VECTOR_DIMENSIONS,
        build_vector_store,
        delete_collection,
        embedding_model_for_documents,
        get_all_docs_from_store,
        list_lectures,
        load_vector_store,
        new_collection_name,
        update_lecture_collection,
    )

    lecture_id = str(lecture["id"])
    old_collection = str(lecture.get("collection_name") or lecture_id)
    owner_user_id = lecture.get("owner_user_id")

    old_store = load_vector_store(
        old_collection,
        owner_user_id=owner_user_id,
        inspection_only=True,
    )
    docs = get_all_docs_from_store(old_store)
    if not docs:
        print(f"SKIP {lecture_id}: no chunks found")
        return False

    current_model = embedding_model_for_documents(docs)
    if current_model == DEFAULT_EMBEDDING_MODEL and not force:
        print(f"SKIP {lecture_id}: already indexed with {current_model}")
        return False

    print(
        f"{ 'DRY RUN' if dry_run else 'REINDEX' } {lecture_id}: "
        f"{current_model} -> {DEFAULT_EMBEDDING_MODEL}; chunks={len(docs)}; "
        f"dimensions={VECTOR_DIMENSIONS}"
    )
    if dry_run:
        return True

    new_collection = new_collection_name()
    new_store = None
    pointer_switched = False
    try:
        new_store = build_vector_store(
            docs,
            reset=True,
            collection_name=new_collection,
            owner_user_id=owner_user_id,
        )
        verified_docs = get_all_docs_from_store(new_store)
        if len(verified_docs) != len(docs):
            raise RuntimeError(
                f"Verification failed for {lecture_id}: expected {len(docs)} chunks, "
                f"found {len(verified_docs)}."
            )
        observed_models = {
            str((doc.metadata or {}).get("embedding_model", ""))
            for doc in verified_docs
        }
        observed_dimensions = {
            int((doc.metadata or {}).get("embedding_dimensions", -1))
            for doc in verified_docs
        }
        if observed_models != {DEFAULT_EMBEDDING_MODEL}:
            raise RuntimeError(
                f"Verification failed for {lecture_id}: unexpected embedding metadata {observed_models}."
            )
        if observed_dimensions != {VECTOR_DIMENSIONS}:
            raise RuntimeError(
                f"Verification failed for {lecture_id}: unexpected dimensions {observed_dimensions}."
            )

        if not update_lecture_collection(lecture_id, new_collection):
            raise RuntimeError(f"Could not update lecture registry for {lecture_id}.")
        pointer_switched = True
        print(f"UPDATED {lecture_id}: active collection is now {new_collection}")

        try:
            delete_collection(old_collection, owner_user_id=owner_user_id)
            print(f"CLEANED {lecture_id}: removed old collection {old_collection}")
        except Exception as cleanup_error:
            print(
                f"WARNING {lecture_id}: new collection is active, but old collection "
                f"{old_collection} could not be removed: {cleanup_error}"
            )
        return True
    except Exception:
        if not pointer_switched:
            try:
                delete_collection(new_collection, owner_user_id=owner_user_id)
            except Exception as cleanup_error:
                print(f"WARNING: could not remove incomplete collection {new_collection}: {cleanup_error}")
        raise


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Safely re-index existing Campus Study Desk lectures with the configured embedding model."
    )
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--all", action="store_true", help="re-index every accessible lecture")
    selection.add_argument("--lecture-id", help="re-index one stable lecture ID")
    parser.add_argument("--dry-run", action="store_true", help="show intended changes without writing")
    parser.add_argument("--force", action="store_true", help="re-index even if the lecture already uses the configured model")
    args = parser.parse_args()

    from core.vector_store import get_lecture, list_lectures

    if args.all:
        lectures = list_lectures()
    else:
        lecture = get_lecture(str(args.lecture_id))
        if not lecture:
            parser.error(f"Lecture not found: {args.lecture_id}")
        lectures = [lecture]

    if not lectures:
        print("No lectures were found.")
        return 0

    changed = 0
    for lecture in lectures:
        changed += int(reindex_lecture(lecture, dry_run=args.dry_run, force=args.force))
    print(f"Finished. {'Would re-index' if args.dry_run else 'Re-indexed'} {changed} lecture(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
