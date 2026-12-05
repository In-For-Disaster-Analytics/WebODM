import os
import re

from django.contrib.staticfiles import finders
from django.test import Client

from .classes import BootTestCase
from django.contrib import admin as django_admin
from django.contrib.messages import get_messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.template import Context, Template
from django.test import RequestFactory

from app.models import Theme
from app.contexts.settings import load as load_settings

class TestSettings(BootTestCase):

    def setUp(self):
        pass

    def tearDown(self):
        pass

    def test_settings(self):
        c = Client()
        c.login(username="testuser", password="test1234")

        # Get a page
        res = c.get('/dashboard/', follow=True)
        body = res.content.decode("utf-8")

        # There shouldn't be a footer by default
        self.assertFalse("<footer>" in body)

        # A strong purple color is not part of the default theme
        purple = "8400ff"
        self.assertFalse(purple in body)

        # But colors from the theme are
        theme = load_settings()["SETTINGS"].theme
        self.assertTrue(theme.primary in body)

        # Let's change the theme
        theme.primary = purple # add color
        theme.html_footer = "<p>hello</p>"
        theme.save()

        # Get a page
        res = c.get('/dashboard/', follow=True)
        body = res.content.decode("utf-8")

        # We now have a footer
        self.assertTrue("<footer><p>hello</p></footer>" in body)

        # Purple is in body also
        # TODO: this does not work on GitHub actions ?!
        # self.assertTrue(purple in body)





class TestWoThemeColor(BootTestCase):
    """The wo_theme_color tag (fork, UX-49)."""

    def setUp(self):
        pass

    def tearDown(self):
        pass

    def render(self, field, theme=None, with_settings=True):
        ctx = {'SETTINGS': type('S', (), {'theme': theme})()} if with_settings else {}
        return Template('{% load wo_tokens %}{% wo_theme_color "' + field + '" %}').render(Context(ctx)).strip()

    def theme(self, **values):
        return type('T', (), values)()

    def test_a_stored_value_is_written_as_six_digit_hex(self):
        self.assertEqual(self.render('primary', self.theme(primary='#222222')), '#222222')
        self.assertEqual(self.render('primary', self.theme(primary='#ABC')), '#aabbcc')

    def test_an_invalid_value_falls_back_to_the_model_default_not_blue(self):
        self.assertEqual(self.render('header_background', self.theme(header_background='nope')), '#3498db')
        self.assertEqual(self.render('primary', self.theme(primary='')), '#2c3e50')

    def test_missing_settings_or_theme_give_the_default_and_do_not_raise(self):
        self.assertEqual(self.render('border', with_settings=False), '#e7e7e7')
        self.assertEqual(self.render('border', theme=self.theme()), '#e7e7e7')  # no such attribute
        self.assertEqual(self.render('border', theme=None), '#e7e7e7')

    def test_a_page_head_has_the_production_style_block(self):
        c = Client()
        c.login(username="testuser", password="test1234")
        theme = load_settings()["SETTINGS"].theme
        theme.header_background = '#222222'
        theme.save()
        body = c.get('/dashboard/', follow=True).content.decode("utf-8")
        self.assertIn('--wo-header-bg: #222222;', body)


class TestThemeAdminWarning(BootTestCase):
    """ThemeAdmin.save_model warns about rendering pairs below 4.5:1 and still saves (fork, UX-50)."""

    def setUp(self):
        pass

    def tearDown(self):
        pass

    def save(self, theme):
        request = RequestFactory().post('/admin/app/theme/')
        request.session = {}
        request._messages = FallbackStorage(request)
        model_admin = django_admin.site._registry[Theme]
        model_admin.save_model(request, theme, None, True)
        return [str(m) for m in get_messages(request)]

    def readable_theme(self):
        theme = Theme.objects.first()
        theme.primary, theme.secondary, theme.failed, theme.success, theme.highlight = \
            '#222222', '#ffffff', '#ffcbcb', '#cbffcd', '#f7f7f7'
        theme.header_background, theme.header_primary, theme.button_primary = '#222222', '#ffffff', '#2c3e50'
        return theme

    def test_a_failing_pair_warns_once_and_the_save_succeeds(self):
        theme = self.readable_theme()
        theme.failed = theme.primary  # text on the failed notice is 1:1
        messages = self.save(theme)
        self.assertEqual(len(messages), 1)
        self.assertIn('Primary on Failed', messages[0])
        theme.refresh_from_db()
        self.assertEqual(theme.failed.lower(), theme.primary.lower())

    def test_readable_values_give_no_warning(self):
        self.assertEqual(self.save(self.readable_theme()), [])

    def test_the_default_theme_warns_about_its_header(self):
        # Model defaults: white on #3498db is 3.16:1 (spec Q9)
        theme = Theme.objects.first()
        for f in ('primary', 'secondary', 'button_primary', 'header_background', 'header_primary',
                  'highlight', 'success', 'failed'):
            setattr(theme, f, Theme._meta.get_field(f).default)
        messages = self.save(theme)
        self.assertEqual(len(messages), 1)
        self.assertIn('Header Primary on Header Background', messages[0])
