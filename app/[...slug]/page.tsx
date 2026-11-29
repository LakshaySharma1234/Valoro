import Storefront from "@/components/storefront";

export const instant = false;

export default async function Page({ params }: { params: Promise<{ slug: string[] }> }) {
  const { slug } = await params;
  return <Storefront page={slug.join("/")} />;
}
