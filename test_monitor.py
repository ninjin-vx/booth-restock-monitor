import unittest, datetime, io, wave
import monitor as m

class TestMonitor(unittest.TestCase):
    def test_urls(self):
        self.assertEqual(m.item_url('https://bzl.booth.pm/items/8980500?x=1'), m.DEFAULT_URL)
        for url in ['https://booth.pm.evil.com/items/1','http://booth.pm/items/1','https://booth.pm/items/1/2','https://booth.pm@evil.com/items/1']:
            with self.assertRaises(ValueError): m.item_url(url)
        self.assertEqual(m.webhook_url('https://discord.com/api/webhooks/123/abc-123'),'https://discord.com/api/webhooks/123/abc-123')
        with self.assertRaises(ValueError): m.webhook_url('https://discord.com.evil.com/api/webhooks/123/abc')
    def test_schedule(self):
        start=datetime.datetime(2026,12,2,21,tzinfo=m.JST).timestamp()
        for i in (30,45,60):
            times=[m.jst(m.next_slot(start+n*i-.1,i)) for n in range(5)]
            self.assertTrue(all(t[-2:] in ['00','15','30','45'] for t in times))
        self.assertEqual([m.jst(m.next_slot(start+i-.1,45)) for i in (0,45,90,135,180)],['21:00:00','21:00:45','21:01:30','21:02:15','21:03:00'])
    def test_quarter_hour(self):
        start=datetime.datetime(2026,12,2,21,tzinfo=m.JST).timestamp()
        self.assertEqual([m.jst(m.next_slot(start+i*900-.1,900)) for i in range(5)],['21:00:00','21:15:00','21:30:00','21:45:00','22:00:00'])
        self.assertEqual(m.scheduled_check(start+0.2,start,'stock',900),start+5)
        self.assertEqual(m.scheduled_check(start+10.2,start+10,'out',900),start+900)
    def test_open_page(self):
        from unittest.mock import Mock, patch
        app=Mock(); app.url.get.return_value=m.DEFAULT_URL
        with patch.object(m.webbrowser,'open',return_value=True) as op, patch.object(m.threading,'Thread') as th:
            m.App.open_page(app)
            th.call_args.kwargs['target']()
            op.assert_called_once_with(m.DEFAULT_URL,new=2)
            app.emit.assert_called_once_with(None,'log','opened')
        app.url.get.return_value='https://example.com/'
        m.App.open_page(app); app.addlog.assert_called_once_with('invalid')
    def test_stock(self):
        def html(button): return '<meta property="og:title" content="FireBird A*"><div class="item-variation">'+button+'</div><div class="related-items"><button>カートに入れる</button></div>'
        self.assertEqual(m.classify_html(html('<a>入荷お知らせメールを受け取る</a>')),('FireBird A*','out'))
        self.assertEqual(m.classify_html(html('<button>カートに入れる</button>')),('FireBird A*','stock'))
        with self.assertRaises(m.MonitorError): m.classify_html(html('<button disabled>カートに入れる</button><span>在庫なし</span>'))
        self.assertEqual(m.classify_html(html('<a>入荷お知らせメールを解除する</a>')),('FireBird A*','out'))
        with self.assertRaises(m.MonitorError): m.classify_html(html('<span>在庫なし</span>'))
        self.assertEqual(m.classify_html(html('<a>入荷お知らせメールを受け取る</a><button>カートに入れる</button>')),('FireBird A*','stock'))
        with self.assertRaises(m.MonitorError): m.classify_html(html('<p>購入できるか不明</p>'))
    def test_audio(self):
        with wave.open(io.BytesIO(m.sound_bytes('test',0))) as w: self.assertEqual(set(w.readframes(w.getnframes())),{0})
        with wave.open(io.BytesIO(m.sound_bytes('test',70))) as w: self.assertGreater(len(set(w.readframes(w.getnframes()))),1)
    def test_dynamic_schedule(self):
        start=datetime.datetime(2026,12,2,21,tzinfo=m.JST).timestamp()
        for interval in (30,45,60):
            self.assertEqual(m.scheduled_check(start+.2,start,'stock',interval),start+5)
            self.assertEqual(m.scheduled_check(start+5.2,start+5,'stock',interval),start+10)
            self.assertEqual(m.scheduled_check(start+10.2,start+10,'out',interval),start+interval)
            self.assertEqual(m.scheduled_check(start+7,start,'stock',interval),start+10)
    def test_bundled_audio(self):
        for kind in ('stock','failed','test'):
            self.assertTrue((m.ROOT/'assets'/f'{kind}.wav').is_file())
            with wave.open(io.BytesIO(m.sound_bytes(kind,70))) as w:
                self.assertGreater(w.getnframes()/w.getframerate(),2)
        with wave.open(io.BytesIO(m.sound_bytes('stock',70))) as w:
            self.assertGreaterEqual(w.getnframes()/w.getframerate(),2.6)
    def test_retry_network_and_unknown(self):
        from unittest.mock import Mock, patch
        app=Mock(); app.request_not_before=0.0; stop=Mock(); stop.is_set.return_value=False
        stop.wait.side_effect=[False,False,False,True]
        with patch.object(m,'ntp_sync',return_value=(1000,0)), patch.object(m.time,'monotonic',return_value=0), patch.object(m,'scheduled_check',return_value=1000), patch.object(m,'check_stock',side_effect=[m.MonitorError('Network connection failed'),m.MonitorError('Stock status not recognized'),('FireBird A*','stock')]) as check:
            m.App.monitor(app,1,stop,m.DEFAULT_URL,'',60)
        self.assertEqual(check.call_count,3)
        failures=[c.args for c in app.emit.call_args_list if c.args[1]=='failure']
        self.assertEqual([(c[3],c[4]) for c in failures],[(1030,True),(1030,False)])
        self.assertEqual([c.args[0] for c in stop.wait.call_args_list],[0,30,30,0])
        self.assertIn((1,'result','FireBird A*','stock'),[c.args for c in app.emit.call_args_list])
    def test_stop_during_retry(self):
        from unittest.mock import Mock, patch
        app=Mock(); app.request_not_before=0.0; stop=Mock(); stop.is_set.return_value=False; stop.wait.side_effect=[False,True]
        with patch.object(m,'ntp_sync',return_value=(1000,0)), patch.object(m.time,'monotonic',return_value=0), patch.object(m,'scheduled_check',return_value=1000), patch.object(m,'check_stock',side_effect=m.MonitorError('HTTP 429',75)) as check:
            m.App.monitor(app,1,stop,m.DEFAULT_URL,'',60)
        self.assertEqual(check.call_count,1)
        self.assertEqual(stop.wait.call_args.args,(75,))
    def test_restart_respects_previous_deadline(self):
        from unittest.mock import Mock, patch
        app=Mock(); app.request_not_before=75.0
        stop=Mock(); stop.is_set.return_value=False; stop.wait.return_value=True
        with patch.object(m,'ntp_sync',return_value=(1000,0)), patch.object(m.time,'monotonic',return_value=0), patch.object(m,'check_stock') as check:
            m.App.monitor(app,1,stop,m.DEFAULT_URL,'',30)
        check.assert_not_called()
        self.assertGreaterEqual(stop.wait.call_args.args[0],75)
    def test_start_button_no_cooldown(self):
        from unittest.mock import Mock
        app=Mock(); app.state='stopped'; app.worker=None; app.next=None; app.last=None
        app.now.return_value=1000; app.t.side_effect=lambda k:k; app.buttons={'start':Mock()}
        m.App.tick(app)
        app.buttons['start'].config.assert_called_once_with(state='normal',text='start')
    def test_failure_ui(self):
        import queue
        from unittest.mock import Mock
        app=Mock(); app.events=queue.Queue(); app.events.put((1,'failure',('Network connection failed',1030,True))); app.runid=1; app.state='running'; app.volume.get.return_value=70
        m.App.pump(app)
        self.assertEqual(app.state,'retrying'); self.assertEqual(app.next,1030); self.assertEqual(app.stock,'unknown')
        app.audio.play.assert_called_once_with('failed',70); app.open_page.assert_called_once()
if __name__=='__main__': unittest.main()
