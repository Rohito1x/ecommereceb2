"""Support email OTP sign-in and verified-email password reset.

Revision ID: 0014_email_login_otp
Revises: 0013_login_by_email
Create Date: 2026-12-18
"""

from alembic import op

revision = "0014_email_login_otp"
down_revision = "0013_login_by_email"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_email_otp_purpose", "email_otp_codes", type_="check")
    op.create_check_constraint(
        "ck_email_otp_purpose",
        "email_otp_codes",
        "purpose IN ('login','verify_email','signup','password_reset')",
    )

    op.drop_constraint("ck_email_ver_tokens_purpose", "email_verification_tokens", type_="check")
    op.create_check_constraint(
        "ck_email_ver_tokens_purpose",
        "email_verification_tokens",
        "purpose IN ('verify_email','signup','password_reset')",
    )

    op.execute(
        """
        CREATE FUNCTION auth_reset_password_by_email(p_email text, p_password_hash text)
        RETURNS TABLE(user_id bigint, tenant_id bigint)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_user_id bigint;
          v_tenant_id bigint;
          v_phone text;
          v_email text := lower(btrim(p_email));
        BEGIN
          UPDATE users
             SET password_hash = p_password_hash,
                 password_changed_at = clock_timestamp()
           WHERE email IS NOT NULL
             AND email_verified_at IS NOT NULL
             AND lower(email) = v_email
          RETURNING id, users.tenant_id, users.phone INTO v_user_id, v_tenant_id, v_phone;

          IF v_user_id IS NULL THEN
            RETURN;
          END IF;

          UPDATE session_tokens
             SET revoked_at = now()
           WHERE session_tokens.user_id = v_user_id
             AND revoked_at IS NULL;

          DELETE FROM auth_login_attempts
           WHERE phone = v_phone OR phone = ('email:' || v_email);

          RETURN QUERY SELECT v_user_id, v_tenant_id;
        END;
        $$
        """
    )
    op.execute("GRANT EXECUTE ON FUNCTION auth_reset_password_by_email(text, text) TO himagiri_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS auth_reset_password_by_email(text, text)")
    op.execute("DELETE FROM email_verification_tokens WHERE purpose = 'password_reset'")
    op.drop_constraint("ck_email_ver_tokens_purpose", "email_verification_tokens", type_="check")
    op.create_check_constraint(
        "ck_email_ver_tokens_purpose",
        "email_verification_tokens",
        "purpose IN ('verify_email','signup')",
    )
    op.execute("DELETE FROM email_otp_codes WHERE purpose = 'login'")
    op.drop_constraint("ck_email_otp_purpose", "email_otp_codes", type_="check")
    op.create_check_constraint(
        "ck_email_otp_purpose",
        "email_otp_codes",
        "purpose IN ('verify_email','signup','password_reset')",
    )
