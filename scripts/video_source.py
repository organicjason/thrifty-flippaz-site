"""One approved clip folder for the production phone editor and Studio."""
import hashlib

# Bind the private configuration to the single approved read-only source.
PHONE_ROOT_SHA256 = '3696a12ea805cd26206c9397ab8cdb29631b480b3ecb0dd7c250e92264083db9'


def intake_remote(config):
    folder = config['folder']
    if hashlib.sha256(folder.encode()).hexdigest() != PHONE_ROOT_SHA256:
        raise ValueError('unapproved intake')
    return 'tf,root_folder_id=' + folder + ':'
