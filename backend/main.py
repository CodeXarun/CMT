import argparse

from src.pipeline.processor import process_applications


def main():

    parser = argparse.ArgumentParser(
        description="CMT Application Processing System"
    )

    parser.add_argument(
        "--input",
        required=True,
        help="Folder containing application files"
    )

    parser.add_argument(
        "--output",
        required=True,
        help="Folder where output files will be saved"
    )

    parser.add_argument(
        "--offline",
        action="store_true",
        help="Run without using an AI model"
    )

    parser.add_argument(
        "--require-llm",
        action="store_true",
        help="Require live LLM drafts and fail without offline fallback"
    )

    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume from existing drafts.jsonl and reuse matching LLM drafts"
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Process only the first N current applications (for small live test runs)"
    )

    args = parser.parse_args()

    process_applications(
        args.input,
        args.output,
        offline=args.offline,
        require_llm=args.require_llm,
        resume=args.resume,
        limit=args.limit
    )


if __name__ == "__main__":
    main()
