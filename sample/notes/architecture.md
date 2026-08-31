# Architecture notes

The storage layer keeps an inverted index on disk. Every term maps to a
posting list, and each posting records where the term occurs. We chose a
delta sync over a full rebuild because most files never change between runs.

The ranking model is state of the art for something this small: TF-IDF with
log smoothing. Nothing exotic, but it behaves predictably.
