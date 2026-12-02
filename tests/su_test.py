# -*- coding: utf-8 -*-
import os
from io import BytesIO

import mitogen.core
import mitogen.su

import testlib


class PasswordPromptTest(testlib.RouterMixin, testlib.TestCase):
    def make_protocol(self, password_prompt=None):
        options = mitogen.su.Options(
            max_message_size=self.router.max_message_size,
            password=u'secret',
            password_prompt=password_prompt,
        )
        conn = mitogen.su.Connection(options, self.router)
        stream = conn.stream_factory()
        stream.conn = conn
        stream.transmit_side = BytesIO()
        return stream.protocol

    def test_su_en(self):
        protocol = self.make_protocol()
        protocol.on_partial_line_received(b'Password: ')
        self.assertEqual(protocol.stream.transmit_side.getvalue(), b'secret\n')

    def test_su_fr(self):
        protocol = self.make_protocol()
        protocol.on_partial_line_received(b'MOT DE PASSE : ')
        self.assertEqual(protocol.stream.transmit_side.getvalue(), b'secret\n')

    def test_su_zh_CN(self):
        protocol = self.make_protocol()
        prompt = u'密码： '.encode('utf-8')
        # Split inside the fullwidth colon to simulate two terminal reads.
        protocol.on_receive(None, prompt[:7])
        self.assertEqual(protocol.stream.transmit_side.getvalue(), b'')
        protocol.on_receive(None, prompt[7:])
        self.assertEqual(protocol.stream.transmit_side.getvalue(), b'secret\n')

    def test_su_ru(self):
        protocol = self.make_protocol()
        protocol.on_partial_line_received(u'ПАРОЛЬ: '.encode('utf-8'))
        self.assertEqual(protocol.stream.transmit_side.getvalue(), b'secret\n')

    def test_unrelated_partial_line(self):
        protocol = self.make_protocol()
        protocol.on_partial_line_received(b'su: informational message')
        self.assertEqual(protocol.stream.transmit_side.getvalue(), b'')

    def test_custom_prompt(self):
        for prompt in (b'Enter [PIN]', u'Enter [PIN]'):
            protocol = self.make_protocol(password_prompt=prompt)
            protocol.on_partial_line_received(b'Password: ')
            protocol.on_partial_line_received(b'enter p')
            self.assertEqual(protocol.stream.transmit_side.getvalue(), b'')
            protocol.on_partial_line_received(b'ENTER [PIN] ')
            self.assertEqual(protocol.stream.transmit_side.getvalue(), b'secret\n')


class ConstructorTest(testlib.RouterMixin, testlib.TestCase):
    stub_su_path = testlib.data_path('stubs/stub-su.py')

    def run_su(self, **kwargs):
        context = self.router.su(
            su_path=self.stub_su_path,
            **kwargs
        )
        argv = eval(context.call(os.getenv, 'ORIGINAL_ARGV'))
        return context, argv

    def test_basic(self):
        context, argv = self.run_su()
        self.assertEqual(argv[1], 'root')
        self.assertEqual(argv[2], '-c')


class SuMixin(testlib.DockerMixin):
    stub_su_path = testlib.data_path('stubs/stub-su.py')

    def test_slow_auth_failure(self):
        # #363: old input loop would fail to spot auth failure because of
        # scheduling vs. su calling write() twice.
        os.environ['DO_SLOW_AUTH_FAILURE'] = '1'
        try:
            self.assertRaises(mitogen.su.PasswordError,
                lambda: self.router.su(su_path=self.stub_su_path)
            )
        finally:
            del os.environ['DO_SLOW_AUTH_FAILURE']

    def test_password_required(self):
        ssh = self.docker_ssh(
            username='mitogen__has_sudo',
            password='has_sudo_password',
        )
        e = self.assertRaises(mitogen.core.StreamError,
            lambda: self.router.su(via=ssh)
        )
        self.assertIn(mitogen.su.password_required_msg, str(e))

    def test_password_incorrect(self):
        ssh = self.docker_ssh(
            username='mitogen__has_sudo',
            password='has_sudo_password',
        )
        e = self.assertRaises(mitogen.core.StreamError,
            lambda: self.router.su(via=ssh, password='x')
        )
        self.assertIn(mitogen.su.password_incorrect_msg, str(e))

    def test_password_okay(self):
        ssh = self.docker_ssh(
            username='mitogen__has_sudo',
            password='has_sudo_password',
        )
        context = self.router.su(via=ssh, password='rootpassword')
        self.assertEqual(0, context.call(os.getuid))


for distro_spec in testlib.DISTRO_SPECS.split():
    dockerized_ssh = testlib.DockerizedSshDaemon(distro_spec)
    klass_name = 'SuTest%s' % (dockerized_ssh.distro.capitalize(),)
    klass = type(
        klass_name,
        (SuMixin, testlib.TestCase),
        {'dockerized_ssh': dockerized_ssh},
    )
    globals()[klass_name] = klass
