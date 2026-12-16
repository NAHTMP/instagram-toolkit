"""Run the Community Detector CLI."""

import logging

from instagram_toolkit.core.cli import configure_logging, create_parser


def main() -> None:
    parser = create_parser("E04 - Community Detector (scaffold only)")
    args = parser.parse_args()
    configure_logging(args.log_level)
    logging.getLogger(__package__).info("No analysis implemented yet.")


if __name__ == "__main__":
    main()
