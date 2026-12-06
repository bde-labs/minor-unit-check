import copy
import io
import json
import re
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from minor_unit_check import InputError, check_document, run_cli
from minor_unit_check.validation import parse_json

ISO = 'iso4217:2026-09-17'
CLDR = 'cldr:49'
STRIPE = 'processor:stripe-2026-12-01'


def record(currency='USD', major='12.34', minor=1234, **changes):
    r = dict(id='x', date='2025-12-31', currency=currency, table=ISO, kind='charge')
    if major is not None: r['major'] = major
    if minor is not None: r['minor'] = minor
    r.update(changes)
    return r


def conversion(major='100.00', result='51.13', **changes):
    r = record('BGN', major, None, kind='convert', rounding='half_up', stated={'target_currency': 'EUR', 'major': result})
    r.update(changes)
    return r


def check(*records):
    return check_document({'records': list(records)}, 'input')[1]


def cli_doc(doc):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'doc.json'
        path.write_text(json.dumps(doc))
        return cli([str(path)])


def cli(args):
    out, err = io.StringIO(), io.StringIO()
    status = run_cli(args, out, err)
    return status, out.getvalue(), err.getvalue()


class CheckerTests(unittest.TestCase):
    def test_help_exits_zero(self):
        for option in ('-h', '--help'):
            status, out, err = cli([option])
            self.assertEqual(status, 0); self.assertIn('Usage', out); self.assertIn('not accounting', out); self.assertEqual(err, '')

    def test_missing_file_arg_and_unknown_option_exit_two(self):
        for args in ([], ['--bogus'], ['--json', '--bogus'], ['--help', '--bogus'], ['--json', '-h', '--bogus']):
            status, out, err = cli(args)
            self.assertEqual((status, out), (2, '')); self.assertTrue(err)

    def test_cli_exit_two_fixtures(self):
        for name in ('invalid_json', 'unknown_table', 'non_integer_minor', 'unknown_currency', 'bad_date', 'missing'):
            for prefix in ([], ['--json']):
                status, out, err = cli(prefix + [f'tests/fixtures/{name}.json'])
                self.assertEqual((status, out), (2, '')); self.assertEqual(len(err.splitlines()), 1)

    def test_fail_closed_schema_rejections(self):
        for text in ('{"records":NaN}', '{"records":Infinity}', '{"records":-Infinity}', '{"records":[],"records":[]}'):
            with self.assertRaises(InputError): parse_json(text)
        no_rounding_convert = {k: v for k, v in conversion().items() if k != 'rounding'}
        invalid = [record(extra=1), record(stated={'bad': 1}), record(minor=True), record(minor=12.0), record(major=12), record(date='2026-W03-4'), record(id='x\n'), record(currency='USD\n'), record(date='2025-12-31\n'), record(major='12.34\n'), record(stated={'major':'1'}), record(kind='display'), no_rounding_convert, conversion(rounding=None), conversion(currency='USD')]
        for r in invalid:
            with self.subTest(r=r), self.assertRaises(InputError): check(r)
        with self.assertRaises(InputError): check(record(), record())

        original = json.loads(Path('minor_unit_check/tables.json').read_text())
        broken = []
        for section, key, value in ((ISO, 'current', []), (ISO, 'historic', {'BGN': {}}),
                                    (CLDR, 'default', '2'), (STRIPE, 'zero_decimal', [None]),
                                    ('fixed_rates', 'BGN->EUR', {'rate': '0'})):
            data = copy.deepcopy(original)
            data[section][key] = value
            broken.append(json.dumps(data))
        broken.extend(('{', '{"x": 1, "x": 2}'))
        for content in broken + [None]:
            with self.subTest(content=content), patch('minor_unit_check.tables.Path') as path:
                read = path.return_value.with_name.return_value.read_text
                if content is None:
                    read.side_effect = OSError('missing')
                else:
                    read.return_value = content
                for prefix in ([], ['--json']):
                    status, out, err = cli(prefix + ['samples/valid.json'])
                    self.assertEqual((status, out), (2, ''))
                    self.assertEqual(len(err.splitlines()), 1)

    def test_multi_file_exit_two_atomicity(self):
        for prefix in ([], ['--json']):
            status, out, err = cli(prefix + ['samples/valid.json', 'tests/fixtures/invalid_json.json'])
            self.assertEqual((status, out), (2, '')); self.assertTrue(err)

    def test_empty_records_list_exits_zero(self):
        self.assertEqual(check_document({'records': []}, 'x'), (0, []))

    def test_exponent_iso_pass_vectors(self):
        for c, major, minor in [('USD','12.34',1234), ('JPY','500',500), ('BHD','1.234',1234), ('CLF','1.2345',12345), ('IQD','1234.567',1234567), ('USD','12345678901234567890123456789012345.67',1234567890123456789012345678901234567)]:
            self.assertEqual(check(record(c, major, minor)), [])

    def test_exponent_fractional_excess_and_trailing_zero(self):
        for c, major in [('JPY','5.5'), ('JPY','500.0'), ('USD','12.340')]:
            self.assertEqual([(f.check, f.severity) for f in check(record(c, major, 0))], [('exponent','error')])

    def test_exponent_minor_mismatch(self):
        f, = check(record(minor=1235))
        self.assertEqual((f.check, f.expected, f.stated), ('exponent','1234','1235'))

    def test_exponent_cldr_iso_divergence_warning_only(self):
        f, = check(record('IQD','1235',1235,table=CLDR))
        self.assertEqual((f.check, f.severity, f.expected), ('exponent','warning','3'))

    def test_display_loss_iqd_half_up_and_half_even(self):
        for major, mode, shown, expected_loss in [('1234.567','half_up','1235','0.433'), ('1234.500','half_even','1234','0.5')]:
            fs = check(record('IQD',major,None,table=CLDR,kind='display',rounding=mode,display=shown))
            self.assertEqual([(f.check,f.severity) for f in fs], [('exponent','warning'),('display-loss','error')]); self.assertIn('loss '+expected_loss, fs[1].message)
        fs = check(record('IQD','1234.567',None,table=CLDR,kind='display',rounding='half_up',display='1234'))
        self.assertEqual(sum(f.check == 'display-loss' for f in fs), 2)

    def test_display_loss_usd_no_finding(self):
        self.assertEqual(check(record('USD','12.34',None,table=CLDR,kind='display',rounding='half_up')), [])

    def test_display_more_than_34_significant_digits(self):
        big = '12345678901234567890123456789012345.67'
        self.assertEqual(check(record('USD', big, None, kind='display', rounding='half_up', display=big)), [])
        f, = check(record('USD', big, None, kind='display', rounding='half_up', display='12345678901234567890123456789012345.68'))
        self.assertEqual((f.check, f.expected, f.stated), ('display-loss', big, '12345678901234567890123456789012345.68'))
        self.assertIn('loss 0.01', f.message)
        for mode, rounded in [('half_up', '12345678901234567890123456789012346'), ('half_even', '12345678901234567890123456789012346')]:
            fs = check(record('IQD', '12345678901234567890123456789012345.500', None, table=CLDR, kind='display', rounding=mode))
            self.assertEqual([(f.check, f.stated) for f in fs], [('exponent', '0'), ('display-loss', rounded)])
            self.assertIn('loss 0.5', fs[1].message)
        fs = check(record('IQD', '12345678901234567890123456789012344.500', None, table=CLDR, kind='display', rounding='half_even'))
        self.assertEqual(fs[1].stated, '12345678901234567890123456789012344')

    def test_display_loss_keeps_every_digit(self):
        major = '1.123456789012345678901234567890123456789'
        fs = check(record('USD', major, None, table=CLDR, kind='display', rounding='half_up', display='1.13'))
        self.assertEqual([f.check for f in fs], ['exponent', 'display-loss'])
        self.assertIn('loss 0.006543210987654321098765432109876543211', fs[1].message)

    def test_convert_more_than_34_significant_digits(self):
        big = '1955830000000000000000000000000000000.00'
        exact = '1000000000000000000000000000000000000.00'
        self.assertEqual(check(conversion(big, exact)), [])
        r = conversion(big, exact); r['stated']['minor'] = 100000000000000000000000000000000000000
        self.assertEqual(check(r), [])
        f, = check(conversion(big, '1000000000000000000000000000000000000.01'))
        self.assertEqual((f.expected, f.message.endswith('conversion mismatch')), (exact, True))
        major = '123456789012345678901234567890123456.78'
        expected = '63122453900566858521054778733388615.97'
        self.assertEqual(check(conversion(major, expected)), [])
        shortened = '63111110543111111054311111105431111.11'
        f, = check(conversion(major, shortened))
        self.assertEqual(f.expected, expected); self.assertIn('shortened inverted rate 0.5112', f.message)

    def test_amounts_beyond_int_string_digit_limit(self):
        # Python 3.11+ limits int/str conversion to 4300 digits by default.
        whole = '9' * 5000
        fs = check(record('USD', whole + '.995', None, kind='display', rounding='half_up', display=whole + '.99'))
        self.assertEqual([x.check for x in fs], ['exponent', 'display-loss'])
        f = fs[1]
        self.assertEqual((f.expected, f.stated), ('1' + '0' * 5000 + '.00', whole + '.99'))
        self.assertIn('loss 0.005', f.message)
        self.assertEqual(check(record('USD', whole + '.99', None, kind='display', rounding='half_up', display=whole + '.99')), [])
        big = '195583' + '0' * 5000 + '.00'
        self.assertEqual(check(conversion(big, '1' + '0' * 5005 + '.00')), [])
        f, = check(conversion(big, '1' + '0' * 5005 + '.01'))
        self.assertEqual(f.expected, '1' + '0' * 5005 + '.00')
        self.assertEqual(check(record('USD', '1' + '0' * 5000, 10 ** 5002)), [])
        status, out, err = cli_doc({'records': [record('USD', whole + '.99', None, kind='display', rounding='half_up', display=whole + '.99')]})
        self.assertEqual((status, err), (0, ''))

    def test_oversized_expected_minor_mismatch_is_reported(self):
        # The expected minor is an int past the int/str digit limit; the
        # mismatch must be reported, not turned into exit 2.
        f, = check(record('USD', '1' + '0' * 5000, 1))
        self.assertEqual((f.check, f.severity, f.expected, f.stated), ('exponent', 'error', '1' + '0' * 5002, '1'))
        f, = check(record('USD', '-1' + '0' * 5000, -1))
        self.assertEqual((f.expected, f.stated), ('-1' + '0' * 5002, '-1'))
        r = conversion('195583' + '0' * 5000 + '.00', '1' + '0' * 5005 + '.00')
        r['stated']['minor'] = 7
        f, = check(r)
        self.assertEqual((f.check, f.expected, f.stated), ('convert-and-processor', '1' + '0' * 5007, '7'))
        status, out, err = cli_doc({'records': [record('USD', '1' + '0' * 5000, 1)]})
        self.assertEqual((status, err), (1, ''))
        self.assertIn('1' + '0' * 5002, out)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'doc.json'
            path.write_text(json.dumps({'records': [record('USD', '1' + '0' * 5000, 1)]}))
            status, out, err = cli(['--json', str(path)])
        self.assertEqual((status, err), (1, ''))
        self.assertIn('1' + '0' * 5002, out)

    def test_code_date_bgn_windows_and_eur(self):
        for c, date, severity in [('BGN','2025-12-31',None),('BGN','2026-01-15','warning'),('BGN','2026-02-01','error'),('EUR','2026-01-02',None)]:
            fs = check(record(c,'1.00',100,date=date))
            self.assertEqual([f.severity for f in fs], [severity] if severity else [])
        conv_post = check(conversion('100.00', '51.13', date='2026-02-01'))
        self.assertEqual([(f.check, f.severity) for f in conv_post], [('code-date', 'error')])

    def test_code_date_absent_currency_under_cldr(self):
        f, = check(record('ZZZ','1.00',100,table=CLDR))
        self.assertEqual((f.check,f.severity), ('code-date','error'))

    def test_convert_bgn_eur_pass_vectors(self):
        for amount, result, date in [('100.00','51.13','2026-01-15'),('19.99','10.22','2025-12-31'),('1955.83','1000.00','2026-01-15')]:
            self.assertEqual(check(conversion(amount,result,date=date)), [])

    def test_convert_bgn_eur_wrong_and_shortened_inverted_rate(self):
        for actual, detail in [('51.12','0.5112'),('51.10','0.511'),('50.00','mismatch'),('51.130','excess')]:
            f, = check(conversion(result=actual)); self.assertEqual(f.check,'convert-and-processor'); self.assertIn(detail,f.message)
        for extra in ({'inverted_rate':'0.51'}, {'minor':1}):
            r = conversion(); r['stated'].update(extra); f, = check(r); self.assertEqual(f.severity,'error')

    def test_processor_legacy_two_decimal_isk_and_ugx(self):
        for c in ('ISK','UGX'): self.assertEqual(check(record(c,'5',500,table=STRIPE)), [])
        for major in (None, '5.01'):
            f, = check(record('ISK',major,501,table=STRIPE)); self.assertEqual(f.check,'convert-and-processor')

    def test_processor_zero_decimal_mga_and_jpy(self):
        for c, amount in [('MGA','1000'),('JPY','500')]: self.assertEqual(check(record(c,amount,int(amount),table=STRIPE)), [])
        f, = check(record('MGA','10.50',10,table=STRIPE)); self.assertEqual(f.check,'exponent')

    def test_processor_payout_divisible_by_100_huf_and_twd(self):
        for c, kind, minor, expected in [('HUF','payout',1000,0),('HUF','charge',1045,0),('HUF','payout',1045,1),('TWD','payout',80045,1)]:
            fs = check(record(c,None,minor,table=STRIPE,kind=kind)); self.assertEqual(len(fs),expected)
            if fs: self.assertEqual(fs[0].check,'convert-and-processor')

    def test_samples_valid_exits_zero_text_and_json(self):
        self.assertEqual(cli(['samples/valid.json']), (0,'',''))
        status, out, err = cli(['--json','samples/valid.json']); self.assertEqual((status,err),(0,'')); self.assertEqual(json.loads(out)['summary'], {'records':16,'errors':0,'warnings':0})

    def test_samples_fail_exits_one_text_and_json(self):
        status, out, err = cli(['samples/fail.json']); self.assertEqual((status,err),(1,'')); lines=out.splitlines(); self.assertEqual(len(lines),11)
        for line in lines: self.assertRegex(line, r'^samples/fail\.json:[A-Za-z0-9._-]+ (code-date|exponent|display-loss|convert-and-processor) (error|warning): .+')
        status, out, err = cli(['--json','samples/fail.json']); self.assertEqual((status,err),(1,'')); self.assertEqual(json.loads(out)['summary'], {'records':10,'errors':10,'warnings':1})

    def test_public_export_hygiene_and_tables_citations(self):
        tables = json.loads(Path('minor_unit_check/tables.json').read_text())
        for section in (ISO, CLDR, STRIPE, 'fixed_rates'): self.assertTrue(tables[section]['source'])
        # Assemble private markers so the test itself remains suitable for export.
        forbidden = ['big'+'degenenergy', 'software'+'-factory', '@superficial'+'SI', 'codex'+'-local', 'rusty'+'-prod-codex', 'indexer'+'-v3', '/home/'+'factory']
        for path in Path('.').rglob('*'):
            if path.is_file() and path.suffix in ('.py','.json','.md') or path.name == 'check':
                content = path.read_text(encoding='utf-8')
                for marker in forbidden: self.assertNotIn(marker, content, str(path))


if __name__ == '__main__': unittest.main()
