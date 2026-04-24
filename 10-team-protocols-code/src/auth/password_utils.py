"""
密码工具模块
负责密码的加密和验证
"""

import bcrypt
import logging
from typing import Tuple

logger = logging.getLogger(__name__)


def hash_password(password: str) -> Tuple[str, str]:
    """
    加密密码
    
    Args:
        password: 明文密码
        
    Returns:
        Tuple[str, str]: (加密后的密码, 盐值)
        
    Raises:
        ValueError: 如果密码为空或太短
    """
    if not password:
        raise ValueError("密码不能为空")
    
    if len(password) < 8:
        raise ValueError("密码长度至少需要8个字符")
    
    try:
        # 生成盐值并加密密码
        salt = bcrypt.gensalt()
        hashed = bcrypt.hashpw(password.encode('utf-8'), salt)
        
        logger.info("密码加密成功")
        return hashed.decode('utf-8'), salt.decode('utf-8')
    except Exception as e:
        logger.error(f"密码加密失败: {str(e)}")
        raise RuntimeError(f"密码加密失败: {str(e)}")


def verify_password(password: str, hashed_password: str) -> bool:
    """
    验证密码
    
    Args:
        password: 待验证的明文密码
        hashed_password: 存储的加密密码
        
    Returns:
        bool: 密码是否匹配
        
    Raises:
        ValueError: 如果输入参数无效
    """
    if not password or not hashed_password:
        raise ValueError("密码和加密密码都不能为空")
    
    try:
        # 验证密码
        is_valid = bcrypt.checkpw(
            password.encode('utf-8'),
            hashed_password.encode('utf-8')
        )
        
        if is_valid:
            logger.debug("密码验证成功")
        else:
            logger.warning("密码验证失败")
            
        return is_valid
    except Exception as e:
        logger.error(f"密码验证过程中发生错误: {str(e)}")
        return False