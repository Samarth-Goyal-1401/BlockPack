#!/bin/bash
# Entry point for BlockPack submission
# Usage: ./run.sh <mempool_csv> <block_out_txt>

if [ "$#" -ne 2 ]; then
    echo "Usage: $0 <mempool_csv> <block_out_txt>"
    exit 1
fi

MEMPOOL_CSV=$1
BLOCK_OUT=$2

# Ensure we are using the python environment where blockpack is installed
# Assuming 'python' is the correct interpreter in the evaluation environment
python -m blockpack.cli assemble "$MEMPOOL_CSV" -o "$BLOCK_OUT"
