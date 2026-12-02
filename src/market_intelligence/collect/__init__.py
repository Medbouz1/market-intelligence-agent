"""Collection of official documents: fetch, raw store, collectors, bundle.

It opens the network only to the hosts declared in the ``[collect]`` section of the configuration.
Each official collector is a module with a pure ``parse``; other collectors join a run through
``run.collect(extra_collectors=...)``.
"""
