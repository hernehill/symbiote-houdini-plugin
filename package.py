name = 'symbiote_houdini_plugin'

version = '0.7.0.hh.0.1.0'

authors = [
    'symbiote',
]

description = '''symbiote houdini plugin'''

with scope('config') as c:
    import os
    c.release_packages_path = os.environ['HH_REZ_REPO_RELEASE_EXT']
    c.plugins.release_hook.hh_emailer.recipients = []

requires = [
    'houdini',
    'certifi',
]

private_build_requires = [
]

variants = [
]

def commands():
    env.REZ_SYMBIOTE_HOUDINI_PLUGIN_ROOT = '{root}'
    env.PATH.append('{root}/bin')
    env.PYTHONPATH.append('{root}/packages/symbiote_chat/scripts')
    env.HOUDINI_PACKAGE_DIR.append('{root}/packages')

build_command = 'rez python {root}/rez_build.py'

uuid = 'repository.symbiote-houdini-plugin'
