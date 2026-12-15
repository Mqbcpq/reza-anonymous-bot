import NextAuth from "next-auth";
import Google from "next-auth/providers/google";

const adminEmail = process.env.ADMIN_EMAIL?.trim().toLowerCase();

export const { handlers, auth, signIn, signOut } = NextAuth({
  trustHost: false,
  secret: process.env.AUTH_SECRET,
  session: { strategy: "jwt", maxAge: 60 * 60 * 4 },
  providers: [Google],
  pages: { signIn: "/login" },
  callbacks: {
    async signIn({ profile }) {
      const email = typeof profile?.email === "string" ? profile.email.toLowerCase() : "";
      return Boolean(adminEmail && email && email === adminEmail && profile?.email_verified === true);
    },
    async session({ session }) {
      return session;
    }
  }
});