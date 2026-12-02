# Copyright 2019, David Wilson
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
#
# 1. Redistributions of source code must retain the above copyright notice,
# this list of conditions and the following disclaimer.
#
# 2. Redistributions in binary form must reproduce the above copyright notice,
# this list of conditions and the following disclaimer in the documentation
# and/or other materials provided with the distribution.
#
# 3. Neither the name of the copyright holder nor the names of its contributors
# may be used to endorse or promote products derived from this software without
# specific prior written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
# AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
# ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
# LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
# CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
# SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
# INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
# CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
# ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# POSSIBILITY OF SUCH DAMAGE.

# !mitogen: minify_safe

import logging
import re

import mitogen.core
import mitogen.parent


LOG = logging.getLogger(__name__)

password_incorrect_msg = 'su password is incorrect'
password_required_msg = 'su password is required'

# Password labels recognized by Ansible's su become plugin:
# https://github.com/ansible/ansible/blob/devel/lib/ansible/plugins/become/su.py
# Unicode escapes keep minified source compilable on Python 2 without an
# encoding declaration.
SU_PROMPT_LOCALIZATIONS = (
    u'Password',
    u'\uc554\ud638',
    u'\u30d1\u30b9\u30ef\u30fc\u30c9',
    u'Adgangskode',
    u'Contrase\xf1a',
    u'Contrasenya',
    u'Has\u0142o',
    u'Heslo',
    u'Jelsz\xf3',
    u'L\xf6senord',
    u'M\u1eadt kh\u1ea9u',
    u'Mot de passe',
    u'Parola',
    u'Parool',
    u'Pasahitza',
    u'Passord',
    u'Passwort',
    u'Salasana',
    u'Sandi',
    u'Senha',
    u'Wachtwoord',
    u'\u05e1\u05e1\u05de\u05d4',
    u'\u041b\u043e\u0437\u0438\u043d\u043a\u0430',
    u'\u041f\u0430\u0440\u043e\u043b\u0430',
    u'\u041f\u0430\u0440\u043e\u043b\u044c',
    u'\u0917\u0941\u092a\u094d\u0924\u0936\u092c\u094d\u0926',
    u'\u0936\u092c\u094d\u0926\u0915\u0942\u091f',
    u'\u0c38\u0c02\u0c15\u0c47\u0c24\u0c2a\u0c26\u0c2e\u0c41',
    u'\u0dc4\u0dc3\u0dca\u0db4\u0daf\u0dba',
    u'\u5bc6\u7801',
    u'\u5bc6\u78bc',
    u'\u53e3\u4ee4',
)

# Match a known password label followed by optional whitespace and a colon.
# Unicode case matching handles uppercase forms of non-ASCII labels as well
# as the original English 'Password:' prompt.
PASSWORD_PROMPT_RE = re.compile(
    u'(?:%s)\\s*[:\uff1a]' % u'|'.join(
        re.escape(prompt)
        for prompt in SU_PROMPT_LOCALIZATIONS
    ),
    re.I | re.U,
)
# Bootstrap reads bytes. Every default prompt contains an ASCII or fullwidth
# colon, so a partial line without either can skip Unicode prompt matching.
_PROMPT_SEPARATOR_RE = re.compile(u':|\uff1a'.encode('utf-8'))


class PasswordError(mitogen.core.StreamError):
    pass


class SetupBootstrapProtocol(mitogen.parent.BootstrapProtocol):
    password_sent = False

    def setup_patterns(self, conn):
        """
        Compile connection-specific prompt and authentication failure patterns.
        """
        incorrect_pattern = re.compile(
            mitogen.core.b('|').join(
                re.escape(s.encode('utf-8'))
                for s in conn.options.incorrect_prompts
            ),
            re.I
        )
        prompt = conn.options.password_prompt
        if prompt is None:
            prompt_pattern = _PROMPT_SEPARATOR_RE
            prompt_handler = type(self)._on_possible_password_prompt
        else:
            # A custom prompt is a literal override and can omit the colon.
            # Encode text once so the regex can match incoming bytes directly.
            if isinstance(prompt, mitogen.core.UnicodeType):
                prompt = prompt.encode('utf-8')
            prompt_pattern = re.compile(re.escape(prompt), re.I)
            prompt_handler = type(self)._on_password_prompt

        self.PATTERNS = mitogen.parent.BootstrapProtocol.PATTERNS + [
            (incorrect_pattern, type(self)._on_password_incorrect),
        ]
        # su waits for the password without ending its prompt with a newline.
        self.PARTIAL_PATTERNS = mitogen.parent.BootstrapProtocol.PARTIAL_PATTERNS + [
            (prompt_pattern, prompt_handler),
        ]

    def _on_possible_password_prompt(self, line, _match):
        # A colon can also appear in ordinary output. Require a known label
        # before treating the line as a password prompt.
        match = PASSWORD_PROMPT_RE.search(line.decode('utf-8', 'replace'))
        if match is not None:
            return self._on_password_prompt(line, match)
        return self.on_unrecognized_partial_line_received(line)

    def _on_password_prompt(self, line, match):
        LOG.debug('%r: (password prompt): %r',
                  self.stream.name, line.decode('utf-8', 'replace'))

        if self.stream.conn.options.password is None:
            self.stream.conn._fail_connection(
                PasswordError(password_required_msg)
            )
            return

        if self.password_sent:
            self.stream.conn._fail_connection(
                PasswordError(password_incorrect_msg)
            )
            return

        self.stream.transmit_side.write(
            (self.stream.conn.options.password + '\n').encode('utf-8')
        )
        self.password_sent = True

    def _on_password_incorrect(self, line, match):
        self.stream.conn._fail_connection(
            PasswordError(password_incorrect_msg)
        )


class Options(mitogen.parent.Options):
    username = u'root'
    password = None
    su_path = 'su'
    password_prompt = None
    incorrect_prompts = (
        u'su: sorry',                   # BSD
        u'su: authentication failure',  # Linux
        u'su: incorrect password',      # CentOS 6
        u'authentication is denied',    # AIX
    )

    def __init__(self, username=None, password=None, su_path=None,
                 password_prompt=None, incorrect_prompts=None, **kwargs):
        super(Options, self).__init__(**kwargs)
        if username is not None:
            self.username = mitogen.core.to_text(username)
        if password is not None:
            self.password = mitogen.core.to_text(password)
        if su_path is not None:
            self.su_path = su_path
        if password_prompt is not None:
            self.password_prompt = password_prompt
        if incorrect_prompts is not None:
            self.incorrect_prompts = [
                mitogen.core.to_text(p)
                for p in incorrect_prompts
            ]


class Connection(mitogen.parent.Connection):
    options_class = Options
    stream_protocol_class = SetupBootstrapProtocol

    # TODO: BSD su cannot handle stdin being a socketpair, but it does let the
    # child inherit fds from the parent. So we can still pass a socketpair in
    # for hybrid_tty_create_child(), there just needs to be either a shell
    # snippet or bootstrap support for fixing things up afterwards.
    create_child = staticmethod(mitogen.parent.tty_create_child)
    child_is_immediate_subprocess = False

    def _get_name(self):
        return u'su.' + self.options.username

    def stream_factory(self):
        stream = super(Connection, self).stream_factory()
        stream.protocol.setup_patterns(self)
        return stream

    def get_boot_command(self):
        argv = mitogen.parent.Argv(super(Connection, self).get_boot_command())
        return [self.options.su_path, self.options.username, '-c', str(argv)]
