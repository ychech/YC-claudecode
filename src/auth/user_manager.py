"""
用户管理模块
负责用户的注册、信息管理和验证
"""

import json
import logging
from pathlib import Path
from typing import Dict, Optional, List
from dataclasses import dataclass, asdict
from datetime import datetime

from .password_utils import hash_password, verify_password

logger = logging.getLogger(__name__)


@dataclass
class User:
    """用户数据类"""
    username: str
    email: str
    hashed_password: str
    salt: str
    created_at: str
    last_login: Optional[str] = None
    is_active: bool = True
    failed_attempts: int = 0
    locked_until: Optional[str] = None
    
    def to_dict(self) -> Dict:
        """转换为字典"""
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict) -> 'User':
        """从字典创建用户对象"""
        return cls(**data)


class UserManager:
    """用户管理器"""
    
    def __init__(self, data_file: str = "users.json"):
        """
        初始化用户管理器
        
        Args:
            data_file: 用户数据存储文件路径
        """
        self.data_file = Path(data_file)
        self.users: Dict[str, User] = {}
        self._load_users()
    
    def _load_users(self) -> None:
        """从文件加载用户数据"""
        try:
            if self.data_file.exists():
                with open(self.data_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.users = {
                        username: User.from_dict(user_data)
                        for username, user_data in data.items()
                    }
                logger.info(f"已加载 {len(self.users)} 个用户")
            else:
                logger.info("用户数据文件不存在，将创建新文件")
        except Exception as e:
            logger.error(f"加载用户数据失败: {str(e)}")
            self.users = {}
    
    def _save_users(self) -> None:
        """保存用户数据到文件"""
        try:
            data = {
                username: user.to_dict()
                for username, user in self.users.items()
            }
            
            # 确保目录存在
            self.data_file.parent.mkdir(parents=True, exist_ok=True)
            
            with open(self.data_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            
            logger.debug("用户数据保存成功")
        except Exception as e:
            logger.error(f"保存用户数据失败: {str(e)}")
            raise RuntimeError(f"保存用户数据失败: {str(e)}")
    
    def register(self, username: str, email: str, password: str) -> User:
        """
        注册新用户
        
        Args:
            username: 用户名
            email: 邮箱
            password: 密码
            
        Returns:
            User: 创建的用户对象
            
        Raises:
            ValueError: 如果用户名已存在或输入无效
            RuntimeError: 如果保存失败
        """
        # 输入验证
        if not username or not email or not password:
            raise ValueError("用户名、邮箱和密码都不能为空")
        
        if username in self.users:
            raise ValueError(f"用户名 '{username}' 已存在")
        
        # 检查邮箱是否已被使用
        if any(user.email == email for user in self.users.values()):
            raise ValueError(f"邮箱 '{email}' 已被注册")
        
        # 加密密码
        hashed_password, salt = hash_password(password)
        
        # 创建用户
        current_time = datetime.now().isoformat()
        user = User(
            username=username,
            email=email,
            hashed_password=hashed_password,
            salt=salt,
            created_at=current_time,
            last_login=None,
            is_active=True,
            failed_attempts=0,
            locked_until=None
        )
        
        # 保存用户
        self.users[username] = user
        self._save_users()
        
        logger.info(f"用户 '{username}' 注册成功")
        return user
    
    def authenticate(self, username: str, password: str) -> bool:
        """
        验证用户身份
        
        Args:
            username: 用户名
            password: 密码
            
        Returns:
            bool: 验证是否成功
            
        Raises:
            ValueError: 如果用户不存在或账户被锁定
        """
        if username not in self.users:
            logger.warning(f"用户 '{username}' 不存在")
            return False
        
        user = self.users[username]
        
        # 检查账户状态
        if not user.is_active:
            logger.warning(f"用户 '{username}' 账户已停用")
            return False
        
        # 检查账户是否被锁定
        if user.locked_until:
            lock_time = datetime.fromisoformat(user.locked_until)
            if datetime.now() < lock_time:
                logger.warning(f"用户 '{username}' 账户被锁定")
                return False
        
        # 验证密码
        if verify_password(password, user.hashed_password):
            # 验证成功，重置失败次数
            user.failed_attempts = 0
            user.locked_until = None
            user.last_login = datetime.now().isoformat()
            self._save_users()
            
            logger.info(f"用户 '{username}' 认证成功")
            return True
        else:
            # 验证失败，增加失败次数
            user.failed_attempts += 1
            
            # 如果失败次数超过5次，锁定账户30分钟
            if user.failed_attempts >= 5:
                lock_time = datetime.now().timestamp() + 1800  # 30分钟
                user.locked_until = datetime.fromtimestamp(lock_time).isoformat()
                logger.warning(f"用户 '{username}' 账户因多次失败被锁定")
            
            self._save_users()
            logger.warning(f"用户 '{username}' 认证失败，失败次数: {user.failed_attempts}")
            return False
    
    def get_user(self, username: str) -> Optional[User]:
        """获取用户信息"""
        return self.users.get(username)
    
    def list_users(self) -> List[User]:
        """获取所有用户列表"""
        return list(self.users.values())
    
    def update_user(self, username: str, **kwargs) -> Optional[User]:
        """
        更新用户信息
        
        Args:
            username: 用户名
            **kwargs: 要更新的字段
            
        Returns:
            Optional[User]: 更新后的用户对象，如果用户不存在则返回None
        """
        if username not in self.users:
            return None
        
        user = self.users[username]
        
        # 更新允许的字段
        allowed_fields = ['email', 'is_active']
        for field, value in kwargs.items():
            if field in allowed_fields and hasattr(user, field):
                setattr(user, field, value)
        
        self._save_users()
        logger.info(f"用户 '{username}' 信息已更新")
        return user
    
    def delete_user(self, username: str) -> bool:
        """
        删除用户
        
        Args:
            username: 用户名
            
        Returns:
            bool: 是否删除成功
        """
        if username not in self.users:
            return False
        
        del self.users[username]
        self._save_users()
        
        logger.info(f"用户 '{username}' 已删除")
        return True