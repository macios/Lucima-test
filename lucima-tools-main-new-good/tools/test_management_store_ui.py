"""Real mobile DOM for support persistence, management notes and store stop."""
from copy import deepcopy
import json
from urllib.parse import urlsplit,parse_qs
import unittest

from tools import test_account_switch_ui as base
from backend import activity_store
from tools.test_activity_store import Client,GOODS
from unittest.mock import patch


class ManagementStoreUI(unittest.TestCase):
    setUpClass=classmethod(base.AccountSwitchUI.setUpClass.__func__)
    tearDownClass=classmethod(base.AccountSwitchUI.tearDownClass.__func__)
    tearDown=base.AccountSwitchUI.tearDown

    def setUp(self):
        self.options={};self.clients={key:Client(0) for key in ('alpha','beta')}
        self.patcher=patch.object(activity_store,'catalog',return_value={'shops':GOODS});self.patcher.start();self.addCleanup(self.patcher.stop)
        base.AccountSwitchUI.setUp(self)

    def serve(self,route):
        url=urlsplit(route.request.url);path=url.path
        body=route.request.post_data_json if route.request.method=='POST' else {}
        email=body.get('account')or parse_qs(url.query).get('account',['alpha'])[0]
        def send(data):route.fulfill(content_type='application/json',body=json.dumps(data))
        if path=='/api/activity/store/options':
            send({'activityStore':activity_store.snapshot(self.clients[email],self.options.get(email,{}))});return
        if path=='/api/activity/store/config':
            self.options.setdefault(email,{})[body['store']]=deepcopy(body['options'])
            send({'activityStore':activity_store.snapshot(self.clients[email],self.options[email])});return
        if path=='/api/activity/store/buy':
            result=activity_store.process(self.clients[email],self.options.get(email,{}),body['store'])
            send({'ok':True,'detail':'商店检查完成','activityStore':activity_store.snapshot(self.clients[email],self.options.get(email,{}))});return
        if path=='/api/activity/options':
            send({'scenes':[{'id':'BH806_1_12','name':'活动困难'}], 'teams':[{'id':'T','name':'队伍1'}],
                  'supports':[{'cuid':'123','name':'好友一','hero':{'name':'角色一'}}], 'favorites':[], 'activities':[]});return
        if path=='/api/activity/run':
            self.calls.append((path,email))
            self.clients[email].account_state['ItemContainer']['Items'][0]['Count']=25
            result=activity_store.process(self.clients[email],self.options.get(email,{}),'ActivityH806')
            send({'ok':True,'detail':'活动掉落','storeStop':result['stop'],'storePurchases':result,
                  'activityStore':activity_store.snapshot(self.clients[email],self.options.get(email,{}))});return
        if path=='/api/inventory/manage':
            self.request_bodies.append((path,deepcopy(body)));send({'ok':True,'detail':'整理完成'});return
        base.AccountSwitchUI.serve(self,route)

    def open_activity(self):
        self.page.locator('.act-toggle').click()
        self.page.wait_for_selector('.sup-card[data-cuid="123"]')

    def test_support_selection_survives_tap_poll_rebinding_and_navigation_in_both_themes(self):
        self.open_activity()
        for mode in ('dark','light'):
            self.page.evaluate('mode=>setTheme({mode})',mode)
            selected=self.page.locator('.sup-card[data-cuid="123"]');selected.tap()
            self.page.wait_for_timeout(250)
            self.assertEqual(selected.get_attribute('aria-pressed'),'true')
            self.assertEqual(self.page.evaluate('getActCfg().supportCuid'),'123')
            colors=selected.evaluate('n=>({border:getComputedStyle(n).borderColor,accent:getComputedStyle(document.documentElement).getPropertyValue("--accent").trim(),check:getComputedStyle(n,"::after").content})')
            self.assertIn('✓',colors['check'])
            self.page.evaluate('window.supportNode=document.querySelector(".sup-card.sel"); void loadTasks(); void loadTasks()')
            self.page.wait_for_timeout(70)
            self.assertTrue(self.page.evaluate('supportNode===document.querySelector(".sup-card.sel")'))
            self.page.locator('.sup-card[data-cuid="123"]').press('Enter')
            self.assertEqual(self.page.evaluate('getActCfg().supportCuid'),'123')
        self.page.evaluate("showSection('info');showSection('manual')")
        self.open_activity()
        self.assertEqual(self.page.locator('.sup-card.sel').get_attribute('data-cuid'),'123')
        self.page.screenshot(path=str(base.ROOT/'build/management-store-review/support-selected-mobile.png'))

    def test_inventory_widgets_are_last_and_notes_keep_initial_star_and_locks_clear(self):
        ids=self.page.locator('#taskList > div').evaluate_all('(nodes)=>nodes.slice(-3).map(n=>n.id)')
        self.assertEqual(ids,['manage-roles','manage-bonds','energy-management'])
        self.page.locator('#manage-roles .management-toggle').click()
        self.assertIn('初始三星、四星',self.page.locator('#manage-roles .management-note').inner_text())
        self.assertIn('西尔维纳',self.page.locator('#manage-roles .management-note').inner_text())
        self.page.locator('#manage-bonds .management-toggle').click()
        self.assertEqual(self.page.get_by_label('4星羁绊满破保留张数').input_value(),'2')
        self.page.get_by_label('4星羁绊满破保留张数').fill('3')
        self.page.locator('#manage-bonds .management-run').click()
        self.page.wait_for_function("document.querySelector('#manage-bonds .management-summary').textContent==='整理完成'")
        body=next(body for path,body in self.request_bodies if path=='/api/inventory/manage')
        self.assertEqual(body['options'],{'keep3':2,'keep4':3})
        self.page.screenshot(path=str(base.ROOT/'build/management-store-review/management-mobile.png'))

    def test_store_is_under_activity_and_bought_targets_disable_only_sweep(self):
        self.open_activity()
        self.page.locator('.activity-store-toggle').click()
        self.page.locator('[data-store-item="p"]').locator('..').tap()
        self.page.locator('.activity-store-stop').locator('..').tap()
        self.page.wait_for_function('!activityStorePending.alpha')
        self.clients['alpha'].account_state['StoreRecordContainer']['Records']=[{'StaticID':'p','Store':'ActivityH806','BuyCount':2}]
        self.page.evaluate('loadActivityStore(true)')
        self.page.wait_for_function("document.querySelector('.act-start').disabled")
        self.assertTrue(self.page.locator('.act-store-complete').is_visible())
        self.assertTrue(self.page.locator('.act-scene-slot').evaluate('n=>n.inert'))
        self.page.locator('[data-act-mode="progress"]').click()
        self.assertFalse(self.page.locator('.act-start').is_disabled())
        self.page.locator('[data-act-mode="sweep"]').click()
        self.page.locator('.activity-store-stop').locator('..').tap()
        self.page.wait_for_function("!document.querySelector('.act-start').disabled")
        self.assertFalse(self.page.locator('.act-store-complete').is_visible())
        self.assertTrue(self.page.evaluate("document.querySelector('#act-activity_scene').nextElementSibling.id==='activity-store'"))

    def test_running_sweep_stops_after_purchase_logs_and_exchanges_coins(self):
        self.open_activity();self.page.locator('.activity-store-toggle').click()
        self.page.locator('[data-store-item="p"]').locator('..').tap();self.page.locator('.activity-store-stop').locator('..').tap()
        self.page.wait_for_function('!activityStorePending.alpha')
        self.page.evaluate("setActCfg({count:5,urgentEnabled:false,autoSell:false});document.querySelector('.act-start').click()")
        self.page.wait_for_function("!actRunning.alpha && document.querySelector('.act-start').disabled")
        self.assertEqual(sum(path=='/api/activity/run'for path,_ in self.calls),1)
        self.assertEqual(self.clients['alpha'].account_state['ItemContainer']['Items'][0]['Count'],0)
        self.assertIn('当前所需商品已购满',self.page.evaluate('activeAcc().logRows.map(r=>r.text || JSON.stringify(r)).join("\\n")'))
        self.page.screenshot(path=str(base.ROOT/'build/management-store-review/store-complete-mobile.png'))


if __name__=='__main__':unittest.main()
