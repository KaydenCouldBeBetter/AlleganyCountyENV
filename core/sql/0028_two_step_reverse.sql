DROP FUNCTION public.app_user_is_admin(bigint);
REVOKE ALL ON otp_totp_totpdevice, otp_static_staticdevice, otp_static_statictoken FROM envdb_web;
