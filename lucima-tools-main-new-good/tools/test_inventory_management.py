"""Destructive inventory decisions tested against an authoritative fake server."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from backend import inventory_management as service
from backend.game_client import GameError


def role(index, sid='R3', **fields):
    return {'_id': f'r{index}', 'StaticID': sid, 'Star': 6, 'LV': 1, 'Exp': 0,
            'ImprintLV': 0, 'IsLock': False, 'Locks': [], **fields}


def bond(index, sid='A3', **fields):
    return {'_id': f'a{index}', 'StaticID': sid, 'LV': 1, 'Exp': 0, 'Enhance': 0,
            'IsLock': False, 'EquipRole': '', **fields}


CATALOG = {'roles': {sid: {'star': star, 'sell': True} for sid, star in [('R3',3),('R4',4),('R5',5),('H064',3)]},
           'bonds': {sid: {'star': star, 'sell': True} for sid, star in [('A3',3),('A4',4),('A5',5)]}}


class Client:
    def __init__(self, roles=(), bonds=()):
        self.server = {'RoleDataContainer': {'Roles': deepcopy(list(roles))}, 'Artifacts': {'Datas': deepcopy(list(bonds))}}
        self.account_state = deepcopy(self.server)
        self.calls = []; self.lose_response = False; self.reject_lock = False
    def _auth_data(self, body):return body
    def bootstrap(self):self.account_state=deepcopy(self.server)
    def call(self, route, body):
        self.calls.append((route,deepcopy(body)))
        kind = 'roles' if route.startswith('RoleHandler.') else 'bonds'
        rows = self.server['RoleDataContainer']['Roles'] if kind=='roles' else self.server['Artifacts']['Datas']
        if 'Lock' in route:
            target = next(r for r in rows if r['_id'] == (body['RoleID'] if kind=='roles' else body['ArtifactID']))
            if not self.reject_lock:target['IsLock']=not target['IsLock']
            result={'Roles':[deepcopy(target)]} if kind=='roles' else {'NewArtifact':deepcopy(target)}
        elif 'Imprint' in route or 'Upgrade' in route:
            target=next(r for r in rows if r['_id']==body.get('UpgradRoleID',body.get('ArtifactID')))
            identifier=body['MaterialRoleIDs'][0] if kind=='roles' else body['Materials'][0]['Artifact']['_id']
            donor=next(r for r in rows if r['_id']==identifier)
            assert not donor['IsLock']
            field='ImprintLV' if kind=='roles' else 'Enhance'
            minimum=max(0,CATALOG['roles'][target['StaticID']]['star']-3) if kind=='roles' else 0
            value=donor[field]-minimum+1 if donor[field] else 1
            target[field]=max(target[field],minimum)+value
            assert target[field] <= (7 if kind=='roles' else 5)
            rows.remove(donor)
            result=({'Roles':[deepcopy(target)],'RemoveRoleIDs':[identifier]} if kind=='roles' else
                    {'Artifact':deepcopy(target),'CostItems':[{'Artifact':deepcopy(donor)}]})
        else:
            identifiers=body['RoleIDs'] if kind=='roles' else [r['Artifact']['_id']for r in body['CostItems']]
            removed=[r for r in rows if r['_id']in identifiers]
            assert all(not r['IsLock']for r in removed)
            if kind=='bonds':assert all(r['LV']==1 and not r['EquipRole']for r in removed)
            for r in removed:rows.remove(r)
            result={'Drop':{'Items':[{'Item':{'StaticID':'1','Count':len(removed)*100}}]},
                    'RemoveRoleIDs':identifiers} if kind=='roles' else {
                    'Drop':{'Items':[{'Item':{'StaticID':'1','Count':len(removed)*100}}]},'CostItems':[{'Artifact':r}for r in removed]}
        if self.lose_response:raise TimeoutError('reply lost')
        return result


class LibraryClient(Client):
    def __init__(self, roles=(), bonds=(), library=()):
        super().__init__(roles,bonds)
        self.account_state['AccountSaveData']={'RolePackMaxCount':4,'ArtifactPackMaxCount':4}
        self.server['AccountSaveData']=deepcopy(self.account_state['AccountSaveData'])
        self.account_state['LibraryContainer']={'LibraryDataList':deepcopy(list(library))}
        self.server['LibraryContainer']=deepcopy(self.account_state['LibraryContainer'])
    def bootstrap(self): self.account_state=deepcopy(self.server)
    def call(self,route,body):
        if route=='LibraryHandler.TakeOutLibrary':
            self.calls.append((route,deepcopy(body)))
            picks=body['LibraryDatas'];bag=self.server['RoleDataContainer']['Roles'] if any(r['ItemData']['StaticID'].startswith('R') for r in picks) else self.server['Artifacts']['Datas']
            library=self.server['LibraryContainer']['LibraryDataList']
            for pick in picks:
                row=next(r for r in library if r['_id']==pick['_id']);count=pick['ItemData']['Count']
                for i in range(count):bag.append({'_id':f"taken-{row['_id']}-{i}",'StaticID':pick['ItemData']['StaticID'],'IsLock':False,'ImprintLV':0,'LV':1,'Exp':0,'Enhance':0,'EquipRole':''})
                row['ItemData']['Count']-=count
                if row['ItemData']['Count']==0:library.remove(row)
            return {'Roles':deepcopy(bag)}
        return super().call(route,body)


class InventoryManagement(unittest.TestCase):
    def setUp(self):
        self.patch=patch.object(service,'catalog',return_value=CATALOG);self.patch.start();self.addCleanup(self.patch.stop)

    def test_initial_star_controls_eligibility_and_small_water_shield_is_untouched(self):
        client=Client([role(i)for i in range(10)]+[role(20,'R5',Star=3),role(21,'H064')])
        result=service.run(client,'roles')
        self.assertEqual((result['locked'],result['upgraded'],result['sold']),(1,7,2))
        remaining=service.rows(client,'roles')
        self.assertEqual({r['StaticID']for r in remaining},{'R3','R5','H064'})
        self.assertEqual(next(r for r in remaining if r['StaticID']=='R3')['ImprintLV'],7)
        self.assertFalse(next(r for r in remaining if r['StaticID']=='H064')['IsLock'])

    def test_four_star_imprint_starts_at_native_minimum(self):
        client=Client([role(i,'R4')for i in range(9)])
        result=service.run(client,'roles')
        self.assertEqual((result['upgraded'],result['sold']),(6,2))

    def test_every_manually_locked_character_is_kept_and_filled_before_sale(self):
        client=Client([role(0,IsLock=True,ImprintLV=6),role(1,IsLock=True,ImprintLV=5)]+[role(i)for i in range(2,7)])
        result=service.run(client,'roles')
        self.assertEqual((result['locked'],result['upgraded'],result['sold']),(0,3,2))
        self.assertEqual(len(service.rows(client,'roles')),2)

    def test_insufficient_materials_does_not_sell_or_consume_protected_characters(self):
        client=Client([role(0,IsLock=True),role(1,Locks=['Team']),role(2,IsDispatched=True),
                       role(3,IsFavorite=True),role(4,EquipmentMap={'Weapon':{'_id':'e'}})])
        result=service.run(client,'roles');self.assertEqual(result['sold'],0);self.assertEqual(result['upgraded'],0)

    def test_bonds_lock_two_fill_both_then_sell_only_level_one(self):
        client=Client(bonds=[bond(i)for i in range(15)]+[bond(50,LV=9,IsLock=True,Enhance=5),bond(51,'A5')])
        result=service.run(client,'bonds')
        self.assertEqual((result['locked'],result['upgraded'],result['sold']),(1,5,9))
        self.assertEqual(len(service.rows(client,'bonds')),3)

    def test_more_manual_locks_than_quota_are_all_filled(self):
        client=Client(bonds=[bond(i,IsLock=True,Enhance=4)for i in range(3)]+[bond(i)for i in range(3,8)])
        result=service.run(client,'bonds',{'keep3':2,'keep4':1})
        self.assertEqual((result['locked'],result['upgraded'],result['sold']),(0,3,2))
        self.assertTrue(all(r['IsLock']and r['Enhance']==5 for r in service.rows(client,'bonds')))

    def test_bond_quota_star_settings_are_independent(self):
        client=Client(bonds=[bond(i,'A3',Enhance=5)for i in range(4)]+[bond(i+10,'A4',Enhance=5)for i in range(4)])
        result=service.run(client,'bonds',{'keep3':3,'keep4':1})
        self.assertEqual(result['locked'],4);self.assertEqual(result['sold'],4)
        self.assertEqual([r['StaticID']for r in service.rows(client,'bonds')].count('A3'),3)

    def test_levelled_equipped_unknown_lock_and_unfinished_bonds_are_never_sold(self):
        client=Client(bonds=[bond(0,IsLock=True,Enhance=5),bond(1,IsLock=True,Enhance=5),
             bond(2,LV=2),bond(3,EquipRole='r'),bond(4,IsLock=None),bond(5,Exp=7)])
        self.assertEqual(service.run(client,'bonds')['sold'],0)
        client=Client(bonds=[bond(0,IsLock=True,Enhance=3),bond(1,IsLock=True,Enhance=5),bond(2)])
        result=service.run(client,'bonds');self.assertEqual(result['sold'],0)

    def test_rejected_lock_stops_before_any_consumption(self):
        client=Client([role(i)for i in range(10)]);client.reject_lock=True
        with self.assertRaises(GameError):service.run(client,'roles')
        self.assertEqual(len(client.calls),1)

    def test_lost_reply_is_not_retried_and_next_run_syncs_actual_lock(self):
        client=Client([role(0)]);client.lose_response=True
        with self.assertRaises(TimeoutError):service.run(client,'roles')
        self.assertEqual(len(client.calls),1)
        client.lose_response=False
        result=service.run(client,'roles')
        self.assertEqual(result['locked'],0);self.assertTrue(service.rows(client,'roles')[0]['IsLock'])

    def test_partial_confirmation_requires_authoritative_refresh(self):
        client=Client([role(0,IsLock=True,ImprintLV=7),role(1)])
        original=client.call
        def omit(route,body):
            response=original(route,body);response.pop('RemoveRoleIDs',None);return response
        client.call=omit
        self.assertEqual(service.run(client,'roles')['sold'],1)
        self.assertEqual(len(service.rows(client,'roles')),1)

    def test_checked_library_retrieves_until_capacity_then_tidy_rounds_until_empty(self):
        library=[{'_id':'lib1','ItemData':{'StaticID':'R3','Count':5}}]
        client=LibraryClient([role(0)],library=library)
        result=service.run(client,'roles',{'retrieveLibrary':True})
        self.assertEqual(result['retrieved'],5);self.assertEqual(result['libraryRemaining'],0)
        self.assertTrue(any(route=='LibraryHandler.TakeOutLibrary' for route,_ in client.calls))

    def test_checked_library_retries_after_tidy_frees_bag_space(self):
        library=[{'_id':'lib1','ItemData':{'StaticID':'R3','Count':5}}]
        client=LibraryClient([role(i) for i in range(4)],library=library)
        result=service.run(client,'roles',{'retrieveLibrary':True})
        self.assertFalse(result['blocked']);self.assertEqual(result['libraryRemaining'],0);self.assertEqual(result['retrieved'],5)

    def test_equipped_bond_lock_carries_owner_and_upgrade_updates_role_copy(self):
        worn=bond(0,EquipRole='r0',Enhance=4)
        client=Client([role(0,ArtifactData=deepcopy(worn))],bonds=[worn,bond(1)])
        result=service.run(client,'bonds',{'keep3':1})
        self.assertEqual(result['upgraded'],1)
        self.assertEqual(client.calls[0][1],{'RoleID':'r0','ArtifactID':'a0'})
        self.assertEqual(service.rows(client,'roles')[0]['ArtifactData']['Enhance'],5)


if __name__=='__main__':unittest.main()
