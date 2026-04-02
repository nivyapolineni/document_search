#!/bin/bash

echo "Waiting for OpenSearch cluster..."

until curl -s http://opensearch:9200 > /dev/null 
do
  echo "Opensearch not ready yet..."
  sleep 2
done

echo "OpenSearch ready."


echo "Running incremental indexing..."
python -m cProfile -o profile.out bulk_index.py


echo "Starting Flask..."
python run.py
