// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;

import android.security.KeyChain;
import com.tom_roush.pdfbox.pdmodel.PDDocument;
import com.tom_roush.pdfbox.pdmodel.interactive.digitalsignature.*;
import org.bouncycastle.cert.jcajce.JcaCertStore;
import org.bouncycastle.cms.*;
import org.bouncycastle.cms.jcajce.*;
import org.bouncycastle.operator.jcajce.*;
import java.io.*;
import java.security.PrivateKey;
import java.security.cert.X509Certificate;
import java.util.*;

/** A document signature uses the certificate selected in Android, never the app's release key. */
final class CertificatePdf {
    static File sign(Book b,String alias)throws Exception{
        X509Certificate[] chain=KeyChain.getCertificateChain(b.ctx,alias);
        PrivateKey key=KeyChain.getPrivateKey(b.ctx,alias);
        return sign(b,key,chain);
    }
    static File sign(Book b,PrivateKey key,X509Certificate[] chain)throws Exception{
        if(key==null||chain==null||chain.length==0)throw new IOException("No signing identity is available.");
        chain[0].checkValidity();boolean[] uses=chain[0].getKeyUsage();
        if(uses!=null&&!uses[0]&&!uses[1])throw new IOException("This certificate is not intended for signing.");
        String algo=key.getAlgorithm();
        if(!algo.equalsIgnoreCase("RSA")&&!algo.equalsIgnoreCase("EC"))throw new IOException("Choose an RSA or EC certificate.");
        String algorithm=algo.equalsIgnoreCase("RSA")?"SHA256withRSA":"SHA256withECDSA";
        File input=b.export(b.state.pages),output=File.createTempFile("signed-",".pdf",b.dir);
        try(PDDocument pdf=b.load(input,"");OutputStream out=new FileOutputStream(output);SignatureOptions options=new SignatureOptions()){
            if(!pdf.getSignatureDictionaries().isEmpty())throw new IOException("Use an unsigned source for a new signature.");
            PDSignature sig=new PDSignature();
            sig.setFilter(PDSignature.FILTER_ADOBE_PPKLITE);sig.setSubFilter(PDSignature.SUBFILTER_ADBE_PKCS7_DETACHED);
            sig.setSignDate(Calendar.getInstance());sig.setName(chain[0].getSubjectX500Principal().getName());
            options.setPreferredSignatureSize(32768);
            pdf.addSignature(sig,options);
            ExternalSigningSupport signing=pdf.saveIncrementalForExternalSigning(out);
            CMSSignedDataStreamGenerator generator=new CMSSignedDataStreamGenerator();
            generator.addCertificates(new JcaCertStore(Arrays.asList(chain)));
            generator.addSignerInfoGenerator(new JcaSignerInfoGeneratorBuilder(new JcaDigestCalculatorProviderBuilder().build())
                .build(new JcaContentSignerBuilder(algorithm).build(key),chain[0]));
            ByteArrayOutputStream encoded=new ByteArrayOutputStream();
            try(InputStream bytes=signing.getContent();OutputStream detached=generator.open(encoded,false)){
                Book.copy(bytes,detached,Long.MAX_VALUE);
            }
            signing.setSignature(encoded.toByteArray());
        }finally{input.delete();}
        verify(b,output,chain[0]);return output;
    }
    static void verify(Book b,File file,X509Certificate certificate)throws Exception{
        try(PDDocument pdf=b.load(file,"");InputStream input=new BufferedInputStream(new FileInputStream(file))){
            if(pdf.getNumberOfPages()!=b.state.pages.size()||pdf.getSignatureDictionaries().size()!=1)throw new IOException("Signed PDF verification failed.");
            PDSignature sig=pdf.getSignatureDictionaries().get(0);int[] range=sig.getByteRange();
            if(range.length!=4||range[0]!=0||range[1]<=0||range[2]<=range[1]||range[3]<0||(long)range[2]+range[3]!=file.length())throw new IOException("Incomplete signature.");
            CMSSignedDataParser parsed=new CMSSignedDataParser(new JcaDigestCalculatorProviderBuilder().build(),
                new CMSTypedStream(new COSFilterInputStream(input,range)),sig.getContents());
            try{
                parsed.getSignedContent().drain();
                Collection<SignerInformation> signers=parsed.getSignerInfos().getSigners();
                if(signers.size()!=1||!signers.iterator().next().verify(new JcaSimpleSignerInfoVerifierBuilder().build(certificate)))throw new IOException("Signature verification failed.");
            }finally{parsed.close();}
        }
    }
}
