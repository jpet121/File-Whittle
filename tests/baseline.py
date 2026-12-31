"""Same harness in a fresh process with the unchanged reference engine."""
import runpy
import sys
from tests import reference_engine

sys.modules['engine'] = reference_engine
runpy.run_module('tests.large', run_name='__main__')
