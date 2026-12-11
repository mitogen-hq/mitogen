import sys
import unittest

if sys.version_info >= (3,):
    from unittest import mock
else:
    import mock

import ansible_mitogen.transport_config


MULTILINE_SSH_ARGS = (
    '-o ControlMaster=auto -o ControlPersist=15m \\\n'
    '    -o ServerAliveInterval=30 \\\n'
    '    -i ~/.ssh/id_ed25519'
)
MULTILINE_SSH_ARGS_SPLIT = [
    '-o', 'ControlMaster=auto', '-o', 'ControlPersist=15m',
    '-o', 'ServerAliveInterval=30',
    '-i', '~/.ssh/id_ed25519',
]


class SplitSshArgsTest(unittest.TestCase):
    func = staticmethod(ansible_mitogen.transport_config.split_ssh_args)

    def test_none(self):
        self.assertEqual([], self.func(None))

    def test_empty(self):
        self.assertEqual([], self.func(''))

    def test_quoted(self):
        self.assertEqual(
            ['-o', 'Foo=1', '-o', 'Bar=foo bar'],
            self.func('-o Foo=1 -o Bar="foo bar"'),
        )

    def test_line_continuation(self):
        # https://github.com/mitogen-hq/mitogen/issues/1582
        self.assertEqual(
            MULTILINE_SSH_ARGS_SPLIT, self.func(MULTILINE_SSH_ARGS),
        )


class PlayContextSpecSshArgsTest(unittest.TestCase):
    def test_line_continuation(self):
        options = {
            'ssh_args': MULTILINE_SSH_ARGS,
            'ssh_common_args': '',
            'ssh_extra_args': '',
        }
        connection = mock.Mock()
        connection._get_task_vars.return_value = {}
        connection.get_option.side_effect = (
            lambda name, hostvars: options[name]
        )
        spec = ansible_mitogen.transport_config.PlayContextSpec(
            connection, mock.Mock(), 'ssh', 'host',
        )
        self.assertEqual(MULTILINE_SSH_ARGS_SPLIT, spec.ssh_args())


class MitogenViaSpecSshArgsTest(unittest.TestCase):
    def test_line_continuation(self):
        options = {
            'ssh_args': MULTILINE_SSH_ARGS,
            'ssh_common_args': '',
            'ssh_extra_args': '',
        }
        spec = ansible_mitogen.transport_config.MitogenViaSpec(
            'host', {}, {}, None, None, mock.Mock(), mock.Mock(),
        )
        get_config_value = lambda name, **kwargs: options[name]
        with mock.patch.object(
            ansible_mitogen.transport_config.C.config,
            'get_config_value', side_effect=get_config_value,
        ):
            self.assertEqual(MULTILINE_SSH_ARGS_SPLIT, spec.ssh_args())
