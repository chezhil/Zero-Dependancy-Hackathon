"""Scores documents against a query."""

import math


def score(term_frequency, document_frequency, corpus_size):
    tf = 1.0 + math.log(term_frequency)
    idf = math.log(1.0 + corpus_size / document_frequency)
    return tf * idf
