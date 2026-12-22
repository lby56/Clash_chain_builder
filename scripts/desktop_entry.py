"""Console-free Windows launcher. Use the separate CLI for build and wizard."""
from multiprocessing import freeze_support
import sys

from chain_builder.cli import main

if __name__ == "__main__":
    freeze_support()
    main(["gui", *sys.argv[1:]])
