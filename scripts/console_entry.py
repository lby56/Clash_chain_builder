"""Console entry for the portable Windows build."""
from multiprocessing import freeze_support

from chain_builder.cli import main

if __name__ == "__main__":
    freeze_support()
    main()
