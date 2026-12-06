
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

    args = parser.parse_args()

    process_applications(
        args.input,
        args.output,
        offline=args.offline
    )


if __name__ == "__main__":
    main()
