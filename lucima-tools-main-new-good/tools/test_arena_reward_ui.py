"""Automatic arena/war controls against offline APIs and real frontend code."""
from pathlib import Path
import unittest
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
SOURCE=(ROOT/'frontend/app.js').read_text()


def function(name):
    start=SOURCE.index(f'function {name}(')
    return SOURCE[start:SOURCE.index('\n}',start)+2]


class ArenaRewardUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw=sync_playwright().start();cls.browser=cls.pw.chromium.launch(channel='chrome',headless=True)

    @classmethod
    def tearDownClass(cls):cls.browser.close();cls.pw.stop()

    def setUp(self):
        self.context=self.browser.new_context(viewport={'width':390,'height':844},timezone_id='America/Los_Angeles')
        self.addCleanup(self.context.close)
        self.context.route('**/*',lambda route:route.fulfill(path=str(ROOT/'assets/items/6.png'),content_type='image/png'))
        self.page=self.context.new_page();self.page.set_default_timeout(4000);self.errors=[]
        self.page.on('pageerror',lambda error:self.errors.append(str(error)))
        self.page.set_content('<html data-theme="dark"><head><base href="https://arena.invalid/"></head><body><main><div id="autoList"></div><div id="taskList"></div></main></body></html>')
        for name in ('style.css','opaque-surfaces.css'):self.page.add_style_tag(path=str(ROOT/'frontend'/name))
        self.page.add_style_tag(content='*{animation:none!important;transition:none!important} body{display:block;margin:0;padding:12px;height:auto;min-height:100vh;overflow:visible} main{position:relative;z-index:1;max-width:780px;margin:auto} #autoList{display:flex;flex-direction:column;gap:10px}')
        feature=SOURCE[SOURCE.index('// ---------- 竞技场周奖励（北京时间） ----------'):SOURCE.index('// 单个普通任务：点自己的按钮直接执行')]
        checkbox=SOURCE[SOURCE.index('const checkboxUIHTML ='):SOURCE.index('  </span>`;')+len('  </span>`;')]
        self.page.add_script_tag(content='''
          let activeAccount='alpha',NEXT_CLAIMS={},calls=[],logs=[],pending=false,release,failure='';
          const $=id=>document.getElementById(id);
          const ACCOUNTS={alpha:{params:{},nextClaims:{},toggles:{}},beta:{params:{},nextClaims:{},toggles:{}}};
          const activeAcc=()=>ACCOUNTS[activeAccount],getToggles=()=>activeAcc().toggles;
          const taskIconHTML=()=>'<img class="ticon-img" src="/assets/items/6.png" alt="">';
          const logTo=(...args)=>logs.push(args),refreshStatus=async()=>{},NEXT_WORDS={};
          const api=async(path,body)=>{
            calls.push({path,body:structuredClone(body)});
            if(path!=='/api/arena/reward/config')return {ok:true,results:[]};
            if(pending)await new Promise(resolve=>{release=resolve});
            if(failure)throw Error(failure);
            const cfg={...body.config,enabled:!!ACCOUNTS[body.account].toggles.arena_weekly_reward,nextRunAtMs:1793575800000};
            return {ok:true,params:{arena_weekly_reward:cfg},arenaReward:{...cfg,nextMs:cfg.nextRunAtMs}};
          };
          const syncToggles=async()=>api('/api/toggles',{account:activeAccount,toggles:activeAcc().toggles,params:activeAcc().params});
          const runToggleTasks=async ids=>api('/api/tasks/auto',{account:activeAccount,taskIds:ids});
          const TASK={id:'arena_weekly_reward',name:'竞技场奖励',desc:'自动领取竞技场周奖励，可选黄票或钻石及每周领取时间',ui:'arena_reward'};
          const WAR={id:'guild_war_reward',name:'团战奖励领取',desc:'自动领取上次团战奖励'};
          Date.now=()=>1793574000000;
        '''+checkbox+function('filterEscape')+function('fmtClock')+function('fmtRemain')+function('fmtNextClaim')+feature+function('onToggleChange')+function('renderNextClaims')+function('renderAutoPanel')+function('renderManualPanel')+'''
          function mount(){NEXT_CLAIMS=ACCOUNTS[activeAccount].nextClaims;renderAutoPanel([TASK,WAR]);renderManualPanel([])} mount();
        ''')
        self.assertEqual(self.errors,[])
        self.page.get_by_role('button',name='选项 ▸',exact=True).click()

    def tearDown(self):self.assertEqual(self.errors,[])

    def toggle_enabled(self):self.page.locator('#auto-arena_weekly_reward .switch-wrap').click()

    def saved(self):self.page.wait_for_function("document.querySelector('.arena-reward-feedback').textContent==='已自动保存'")

    def test_auto_defaults_exclusive_rewards_and_options_do_not_enable(self):
        self.assertEqual(self.page.locator('#taskList .arena-reward-widget').count(),0)
        self.assertEqual(self.page.locator('.arena-reward-weekday').input_value(),'1')
        self.assertEqual(self.page.locator('.arena-reward-time').input_value(),'07:30')
        self.assertFalse(self.page.locator('#auto-arena_weekly_reward .switch-in').is_checked())
        self.assertEqual(self.page.evaluate('calls'),[])
        self.page.locator('input[value="2"]').locator('..').click();self.saved()
        self.assertFalse(self.page.locator('input[value="6"]').is_checked())
        self.assertFalse(self.page.locator('#auto-arena_weekly_reward .switch-in').is_checked())
        self.assertEqual(self.page.evaluate('calls.map(row=>row.path)'),['/api/arena/reward/config'])

    def test_auto_save_all_options_survives_account_switch(self):
        self.toggle_enabled()
        self.page.locator('input[value="2"]').locator('..').click()
        self.page.locator('.arena-reward-weekday').select_option('7')
        self.page.locator('.arena-reward-time').fill('23:45')
        self.page.locator('.arena-reward-time').dispatch_event('change');self.saved()
        self.page.wait_for_function("ACCOUNTS.alpha.params.arena_weekly_reward.minute===45")
        body=self.page.evaluate("calls.filter(row=>row.path==='/api/arena/reward/config').at(-1).body")
        self.assertEqual(body,{'account':'alpha','config':{'rewardItem':'2','weekday':7,'hour':23,'minute':45}})
        self.assertTrue(self.page.evaluate("calls.some(row=>row.path==='/api/toggles'&&row.body.toggles.arena_weekly_reward)"))
        self.page.evaluate('mount()')
        self.assertEqual(self.page.locator('.arena-reward-time').input_value(),'23:45')
        self.page.evaluate("activeAccount='beta';mount()")
        self.assertEqual(self.page.locator('.arena-reward-time').input_value(),'07:30')
        self.assertFalse(self.page.locator('#auto-arena_weekly_reward .switch-in').is_checked())

    def test_header_toggle_and_beijing_display_ignore_browser_timezone(self):
        self.toggle_enabled()
        self.page.locator('input[value="2"]').locator('..').click();self.saved()
        text=self.page.locator('.arena-reward-status').inner_text()
        self.assertIn('已开启 · 每周一 07:30（北京时间）',text)
        self.assertIn('下次：11/02 07:30',text)
        self.toggle_enabled();self.page.evaluate('renderArenaRewardStatus()')
        self.assertIn('未开启',self.page.locator('.arena-reward-status').inner_text())

    def test_late_auto_save_never_changes_another_account(self):
        self.page.evaluate('pending=true')
        self.page.locator('input[value="2"]').locator('..').click()
        self.page.wait_for_function("typeof release==='function'")
        self.page.evaluate("activeAccount='beta';mount();release()")
        self.page.wait_for_function("ACCOUNTS.alpha.params.arena_weekly_reward?.rewardItem==='2'")
        self.assertTrue(self.page.locator('input[value="6"]').is_checked())
        self.assertEqual(self.page.evaluate('ACCOUNTS.beta.params'),{})

    def test_failed_auto_save_can_retry(self):
        self.page.evaluate("failure='离线'")
        self.page.locator('input[value="2"]').locator('..').click()
        self.page.wait_for_function("document.querySelector('.arena-reward-feedback').textContent.includes('保存失败')")
        self.assertEqual(self.page.evaluate('ACCOUNTS.alpha.params'),{})
        self.page.evaluate("failure=''")
        self.page.locator('.arena-reward-time').dispatch_event('change');self.saved()
        self.assertEqual(self.page.evaluate('ACCOUNTS.alpha.params.arena_weekly_reward.rewardItem'),'2')

    def test_war_receipt_shows_quantity_and_beijing_claim_time(self):
        self.assertEqual(self.page.locator('[data-id="guild_war_reward"] .tdesc').inner_text(),'自动领取上次团战奖励')
        self.page.evaluate("""() => {
          ACCOUNTS.alpha.nextClaims.guild_war_reward={nextMs:1793575800000,ready:false,
            note:'上次团战黄票 ×62 · 领取时间 2026-10-29 09:15（北京时间）'};
          NEXT_CLAIMS=ACCOUNTS.alpha.nextClaims;renderNextClaims();
        }""")
        text=self.page.locator('[data-id="guild_war_reward"] .tnext').inner_text()
        self.assertIn('黄票 ×62',text);self.assertIn('2026-10-29 09:15（北京时间）',text)

    def test_mobile_desktop_and_themes_have_no_overflow(self):
        folder=ROOT/'build/arena-reward-preview';folder.mkdir(parents=True,exist_ok=True)
        for width,theme in ((360,'dark'),(390,'dark'),(390,'light'),(1280,'light')):
            self.page.set_viewport_size({'width':width,'height':844})
            self.page.evaluate('theme=>document.documentElement.dataset.theme=theme',theme)
            self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            self.assertTrue(self.page.locator('.arena-reward-time').is_visible())
            if (width,theme) in ((390,'dark'),(1280,'light')):self.page.screenshot(path=str(folder/f'{width}-{theme}.png'),full_page=True)


if __name__=='__main__':unittest.main()
