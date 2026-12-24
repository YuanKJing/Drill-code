# Operator/environment implementation; never included in learner workspace.
def reset(self, seed=None, **kwargs):
    if seed is not None:
        self._stack_rng = np.random.default_rng(seed)
    mujoco.mj_resetData(self._model, self._data)
    self.delta_h = float(self._stack_rng.uniform(0, .05))
    self._model.body_pos[self._table_body_id,2] = self._table_z + self.delta_h
    for gid in self._table_leg_geom_ids:
        self._model.geom_size[gid,1] = self._table_leg_half_len0[gid] + self.delta_h
    self.target = np.r_[TARGET_XY, .92+self.delta_h]
    self._model.body_pos[self._model.body('stack_target').id] = self.target
    self._imprint_layout = {'table_height': self.delta_h, 'blocks': {}}
    for i,n in enumerate(self._block_names):
        xy=np.asarray(START_XY[i])+self._stack_rng.uniform(-XY_JITTER,XY_JITTER,2)
        yaw=np.deg2rad(self._stack_rng.uniform(-YAW_DEG,YAW_DEG))
        pose=np.r_[xy,self.target[2]+SIDE/2+.0005,np.cos(yaw/2),0,0,np.sin(yaw/2)]
        self._data.qpos[self._block_qpos[n]:self._block_qpos[n]+7]=pose
        self._imprint_layout['blocks'][n]=pose.tolist()
    self._data.qpos[self._panda_right_dof_ids]=_PANDA_HOME
    self._data.qpos[self._panda_left_dof_ids]=_PANDA_HOME
    self._data.qpos[self._allegro_dof_right_ids]=_ALLEGRO_HOME
    self._data.qpos[self._allegro_dof_left_ids]=_ALLEGRO_HOME
    self._data.ctrl[self._allegro_ctrl_ids]=np.r_[_ALLEGRO_HOME,_ALLEGRO_HOME]
    mujoco.mj_forward(self._model,self._data)
    for side in ('right','left'):
        mid=getattr(self,'_mocap_'+side+'_id')
        self._data.mocap_pos[mid]=self._data.sensor('franka/flange_pos_'+side).data
        self._data.mocap_quat[mid]=self._data.sensor('franka/flange_quat_'+side).data
    self.env_step=0
    self._success_trigger_count=0
    self._illegal_trigger_count=0
    self._pending_illegal_reset=False
    self._pending_illegal_deadline=0
    self._pending_illegal_info=None
    self._prime_rgb_array_renderer()
    return self._compute_observation(), {'succeed':False}

def _compute_success_metrics(self):
    positions=[self._data.body(n).xpos.copy() for n in self._block_names]
    xy=[np.linalg.norm(p[:2]-self.target[:2]) for p in positions]
    adjacent=[np.linalg.norm(positions[i][:2]-positions[i-1][:2]) for i in range(1,N)]
    dz=[abs(p[2]-(self.target[2]+SIDE*(i+.5))) for i,p in enumerate(positions)]
    speeds=[self._data.qvel[self._block_qvel[n]:self._block_qvel[n]+6] for n in self._block_names]
    static=all(np.linalg.norm(v[:3])<LINEAR_TOL and np.linalg.norm(v[3:])<ANGULAR_TOL for v in speeds)
    touched=self.hand_contacts()
    upright=all(self._data.body(n).xmat.reshape(3,3)[2,2]>.98 for n in self._block_names)
    ok=max(xy+adjacent)<=XY_TOL and max(dz)<=HEIGHT_TOL and static and not touched and upright
    # Stateless label: snapshots need no hidden progress counter.
    return bool(ok), {'tower_state':{},'disk_assignment':{},'all_disks_static':static,
        'illegal_state':False,'illegal_reason':'','xy_error_max':max(xy+adjacent),
        'height_error_max':max(dz),'hand_contacts':touched,'upright':upright}

def hand_contacts(self):
    out=[]
    for c in self._data.contact:
        if c.dist>0:continue
        a,b=int(self._model.geom_bodyid[c.geom1]),int(self._model.geom_bodyid[c.geom2])
        if (a in self._block_body_ids and b in self._hand_body_ids) or (b in self._block_body_ids and a in self._hand_body_ids):out.append((a,b))
    return out
