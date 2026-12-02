"""Collection of official documents: fetch, raw store, collectors, bundle.

The only package of the project that opens the network, and only to the hosts declared in the
``[collect]`` section of the configuration. Each collector is a module with a pure ``parse``.
"""
