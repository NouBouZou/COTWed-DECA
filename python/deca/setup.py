from setuptools import setup, find_packages

setup(
    name='deca',
    version='1.0.0',
    description='Tools for ...',
    # packages=['deca', 'deca.cmds', 'deca.gui', ],
    packages=find_packages(),
    url='https://github.com/NouBouZou/COTWed-DECA',
    license='MIT',
    data_files=[('./', ['./deca/process_image.so'])],
)
